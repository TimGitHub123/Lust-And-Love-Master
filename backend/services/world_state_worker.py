from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

from ..database import ChatDatabase
from ..gemini_cli_engine import active_gemini_user_ctx
from ..llm_engine import BaseLLMEngine
from ..story_engine import STORY_SUMMARY_MAX_CHARS, analyze_story_turn, append_story_summary

logger = logging.getLogger("world_state_worker")


@dataclass
class _WorkerJob:
    chat_id: str
    user_id: str
    chat: dict[str, Any]
    characters: list[dict[str, Any]]
    user_text: str
    assistant_text: str
    world_graph: dict[str, Any]
    timeout_sec: float = 35.0
    user_ctx: dict[str, Any] | None = None
    future: asyncio.Future[dict[str, Any]] | None = None
    enqueued_at: float = field(default_factory=time.monotonic)


class WorldStateWorker:
    """Асинхронный фоновый воркер World State Engine с початковой сериализацией и очередью задач."""

    def __init__(self, db: ChatDatabase, logic_llm: BaseLLMEngine, concurrency: int = 2) -> None:
        self.db = db
        self.logic_llm = logic_llm
        self.concurrency = max(1, int(concurrency))
        self._queue: asyncio.Queue[_WorkerJob] = asyncio.Queue()
        self._chat_locks: dict[str, asyncio.Lock] = {}
        self._tasks: list[asyncio.Task[None]] = []
        self._started = False
        self._running = 0
        self._completed = 0
        self._failed = 0
        self._last_chat_id = ""
        self._last_duration_ms = 0
        self._last_error = ""

    def _lock_for(self, chat_id: str) -> asyncio.Lock:
        lock = self._chat_locks.get(chat_id)
        if lock is None:
            lock = asyncio.Lock()
            self._chat_locks[chat_id] = lock
        return lock

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        for idx in range(self.concurrency):
            self._tasks.append(asyncio.create_task(self._loop(idx), name=f"world-state-worker-{idx}"))

    async def stop(self) -> None:
        self._started = False
        tasks, self._tasks = self._tasks, []
        queue, self._queue = self._queue, asyncio.Queue()
        self._chat_locks.clear()
        for t in tasks:
            if not t.done():
                t.cancel()
        # У заданий в очереди ещё нет исполнителя, который мог бы отменить их future.
        while not queue.empty():
            job = queue.get_nowait()
            if job.future is not None:
                job.future.cancel()
            queue.task_done()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def stats(self) -> dict[str, Any]:
        return {
            "started": self._started,
            "workers": len(self._tasks),
            "queued": self._queue.qsize(),
            "running": self._running,
            "completed": self._completed,
            "failed": self._failed,
            "last_chat_id": self._last_chat_id,
            "last_duration_ms": self._last_duration_ms,
            "last_error": self._last_error,
        }

    async def run_turn_analysis(
        self,
        *,
        chat_id: str,
        user_id: str,
        chat: dict[str, Any],
        characters: list[dict[str, Any]],
        user_text: str,
        assistant_text: str,
        world_graph: dict[str, Any],
        timeout_sec: float = 35.0,
        user_ctx: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Ставит анализ хода в очередь воркера и ожидает результат (сохраняя порядок по chat_id)."""
        if not chat.get("story_tracker", True):
            return {
                "turn_updates": {},
                "chat_patch": {},
                "chat": chat,
                "characters": characters,
                "world_graph": world_graph,
            }
        if not self._started:
            self.start()
        if user_ctx is None:
            cur = active_gemini_user_ctx.get()
            user_ctx = dict(cur) if isinstance(cur, dict) else None
        else:
            user_ctx = dict(user_ctx)
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        job = _WorkerJob(
            chat_id=chat_id,
            user_id=user_id,
            chat=chat,
            characters=characters,
            user_text=user_text,
            assistant_text=assistant_text,
            world_graph=world_graph,
            timeout_sec=timeout_sec,
            user_ctx=user_ctx,
            future=fut,
        )
        await self._queue.put(job)
        return await fut

    def enqueue_turn_analysis(
        self,
        *,
        chat_id: str,
        user_id: str,
        chat: dict[str, Any],
        characters: list[dict[str, Any]],
        user_text: str,
        assistant_text: str,
        world_graph: dict[str, Any],
        timeout_sec: float = 35.0,
        user_ctx: dict[str, Any] | None = None,
    ) -> None:
        """Фоновая постановка анализа хода без ожидания (fire-and-forget)."""
        if not chat.get("story_tracker", True):
            return
        if not self._started:
            self.start()
        if user_ctx is None:
            cur = active_gemini_user_ctx.get()
            user_ctx = dict(cur) if isinstance(cur, dict) else None
        else:
            user_ctx = dict(user_ctx)
        self._queue.put_nowait(
            _WorkerJob(
                chat_id=chat_id,
                user_id=user_id,
                chat=chat,
                characters=characters,
                user_text=user_text,
                assistant_text=assistant_text,
                world_graph=world_graph,
                timeout_sec=timeout_sec,
                user_ctx=user_ctx,
                future=None,
            )
        )

    async def _loop(self, worker_idx: int) -> None:
        queue = self._queue
        while True:
            job = await queue.get()
            t0 = time.monotonic()
            self._running += 1
            try:
                async with self._lock_for(job.chat_id):
                    result = await self._execute_job(job)
                self._completed += 1
                self._last_chat_id = job.chat_id
                self._last_duration_ms = int((time.monotonic() - t0) * 1000)
                self._last_error = ""
                if job.future and not job.future.done():
                    job.future.set_result(result)
            except asyncio.CancelledError:
                if job.future and not job.future.done():
                    job.future.cancel()
                raise
            except Exception as exc:
                self._failed += 1
                self._last_chat_id = job.chat_id
                self._last_duration_ms = int((time.monotonic() - t0) * 1000)
                self._last_error = str(exc)[:240]
                logger.warning("WorldStateWorker[%d] error for chat=%s: %s", worker_idx, job.chat_id, exc)
                if job.future and not job.future.done():
                    job.future.set_exception(exc)
            finally:
                self._running = max(0, self._running - 1)
                queue.task_done()

    async def _execute_job(self, job: _WorkerJob) -> dict[str, Any]:
        token = active_gemini_user_ctx.set(dict(job.user_ctx) if isinstance(job.user_ctx, dict) else None)
        try:
            turn_updates = await asyncio.wait_for(
                analyze_story_turn(
                    self.logic_llm,
                    job.chat,
                    job.characters,
                    job.user_text,
                    job.assistant_text,
                    world_graph=job.world_graph,
                ),
                timeout=job.timeout_sec,
            )
        finally:
            active_gemini_user_ctx.reset(token)
        return self.apply_turn_updates(
            chat_id=job.chat_id,
            user_id=job.user_id,
            chat=job.chat,
            characters=job.characters,
            turn_updates=turn_updates,
        )

    def apply_turn_updates(
        self,
        *,
        chat_id: str,
        user_id: str,
        chat: dict[str, Any],
        characters: list[dict[str, Any]],
        turn_updates: dict[str, Any],
    ) -> dict[str, Any]:
        """Атомарно применяет структурированные изменения хода (персонажи, локации, структуры, часы, секреты) в БД."""
        db = self.db
        prev_loc_by_char = {
            (c.get("name") or "").strip().casefold(): (c.get("location_name") or "").strip()
            for c in characters
        }
        for ch_data in turn_updates.get("characters") or []:
            db.upsert_character(chat_id, **ch_data)
            new_loc_clean = (ch_data.get("location_name") or "").strip()
            if new_loc_clean:
                db.upsert_location(chat_id, name=new_loc_clean)
                old_loc_clean = prev_loc_by_char.get((ch_data.get("name") or "").strip().casefold(), "")
                if old_loc_clean and old_loc_clean.casefold() != new_loc_clean.casefold():
                    db.upsert_location_edge(
                        chat_id,
                        from_location=old_loc_clean,
                        to_location=new_loc_clean,
                        travel_note="переход",
                    )

        for loc_data in turn_updates.get("locations") or []:
            db.upsert_location(chat_id, **loc_data)
        for le_data in turn_updates.get("location_edges") or []:
            db.upsert_location_edge(chat_id, **le_data)

        for nt_data in turn_updates.get("new_structure_types") or []:
            nt_key = (nt_data.get("type_key") or "").strip()
            if not nt_key:
                slug = re.sub(r"[^a-z0-9]+", "_", (nt_data.get("name") or "").lower()).strip("_")[:48]
                nt_key = f"auto_{slug or int(time.time())}"
            db.upsert_structure_type(
                type_key=nt_key,
                name=nt_data["name"],
                category=nt_data.get("category") or "custom",
                description=nt_data.get("description") or "",
                fixed_traits=nt_data.get("fixed_traits") or {},
                default_zones=nt_data.get("default_zones") or [],
                default_edges=nt_data.get("default_edges") or [],
                is_builtin=False,
            )

        for st_data in turn_updates.get("structures") or []:
            st_loc = (st_data.get("location_name") or "").strip()
            if st_loc:
                db.upsert_location(chat_id, name=st_loc)
            st_tkey = (st_data.get("type_key") or "").strip()
            st_zones = st_data.get("zones") or []
            st_edges = st_data.get("zone_edges") or []
            if st_tkey and not st_zones and db.get_structure_type(st_tkey):
                saved_st = db.instantiate_structure_from_type(
                    chat_id,
                    name=st_data["name"],
                    location_name=st_loc,
                    type_key=st_tkey,
                    description=st_data.get("description") or "",
                    custom_properties=st_data.get("properties") or None,
                )
            else:
                saved_st = db.upsert_structure(
                    chat_id,
                    name=st_data["name"],
                    location_name=st_loc,
                    type_key=st_tkey,
                    type_name=st_data.get("type_name") or "",
                    description=st_data.get("description") or "",
                    properties=st_data.get("properties") or None,
                )
            if saved_st:
                sid = saved_st["id"]
                for z_item in st_zones:
                    db.upsert_structure_zone(
                        chat_id,
                        sid,
                        name=z_item["name"],
                        floor=z_item.get("floor") or "",
                        description=z_item.get("description") or "",
                        features=z_item.get("features") or "",
                    )
                for ze_item in st_edges:
                    db.upsert_structure_zone_edge(
                        chat_id,
                        sid,
                        from_zone=ze_item["from_zone"],
                        to_zone=ze_item["to_zone"],
                        connection_type=ze_item.get("connection_type") or "проход",
                        is_locked=bool(ze_item.get("is_locked", False)),
                        is_one_way=bool(ze_item.get("is_one_way", False)),
                        note=ze_item.get("note") or "",
                    )

        for del_st in turn_updates.get("delete_structures") or []:
            ds_name = (del_st.get("name") or "").strip()
            if ds_name:
                db.delete_structure_by_name(
                    chat_id,
                    name=ds_name,
                    location_name=(del_st.get("location_name") or "").strip(),
                )

        for edge_data in turn_updates.get("character_edges") or []:
            db.upsert_character_edge(chat_id, **edge_data)
        updated_chars_now = db.list_characters(chat_id)
        protag_now = next((c for c in updated_chars_now if c.get("tag") == "protagonist"), None)
        if protag_now:
            p_name = protag_now["name"]
            for ch_data in turn_updates.get("characters") or []:
                if ch_data.get("tag") != "protagonist" and ch_data.get("is_alive") is not False:
                    db.upsert_character_edge(
                        chat_id,
                        source_name=p_name,
                        target_name=ch_data["name"],
                        weight=int(ch_data.get("relationship", 50)),
                        relation_label=ch_data.get("relationship_label") or "",
                    )

        clk_data = turn_updates.get("clock")
        if isinstance(clk_data, dict) and clk_data:
            db.upsert_story_clock(chat_id, **clk_data)

        cur_clock = db.get_story_clock(chat_id)
        protag_loc_now = (protag_now.get("location_name") or "").strip() if protag_now else ""
        protag_st_now = (protag_now.get("structure_name") or "").strip() if protag_now else ""
        protag_zn_now = (protag_now.get("zone_name") or "").strip() if protag_now else ""
        present_now = [
            c["name"]
            for c in updated_chars_now
            if c.get("is_alive", True)
            and protag_loc_now
            and (c.get("location_name") or "").strip().casefold() == protag_loc_now.casefold()
            and (not protag_st_now or not (c.get("structure_name") or "").strip() or (c.get("structure_name") or "").strip().casefold() == protag_st_now.casefold())
            and (not protag_zn_now or not (c.get("zone_name") or "").strip() or (c.get("zone_name") or "").strip().casefold() == protag_zn_now.casefold())
        ]
        for sec_data in turn_updates.get("secrets") or []:
            kb = sec_data.get("known_by") or present_now
            db.upsert_story_secret(
                chat_id,
                fact=sec_data["fact"],
                known_by=kb,
                hidden_from=sec_data.get("hidden_from") or [],
            )
        for th_data in turn_updates.get("plot_threads") or []:
            db.upsert_plot_thread(chat_id, **th_data)
        for it_data in turn_updates.get("items") or []:
            db.upsert_story_item(chat_id, **it_data)
        ep_data = turn_updates.get("episode")
        if isinstance(ep_data, dict) and ep_data.get("summary"):
            db.add_story_episode(
                chat_id,
                summary=ep_data["summary"],
                day_number=int(cur_clock.get("day_number") or 1),
                location_name=ep_data.get("location_name") or protag_loc_now,
                participants=ep_data.get("participants") or present_now,
                tags=ep_data.get("tags") or [],
            )

        latest_chat = db.get_chat(chat_id, user_id) or chat
        chat_patch: dict[str, Any] = {}
        if turn_updates.get("current_scene"):
            chat_patch["current_scene"] = turn_updates["current_scene"]
        if turn_updates.get("world_setting"):
            chat_patch["world_setting"] = turn_updates["world_setting"]
        if turn_updates.get("protagonist_profile"):
            chat_patch["protagonist_profile"] = turn_updates["protagonist_profile"]
        if turn_updates.get("story_summary_append"):
            old_sum = (latest_chat.get("story_summary") or "").strip()
            merged_sum = append_story_summary(
                old_sum,
                turn_updates["story_summary_append"],
                max_chars=STORY_SUMMARY_MAX_CHARS,
            )
            if merged_sum != old_sum:
                chat_patch["story_summary"] = merged_sum
        updated_chat = db.update_chat(chat_id, user_id, **chat_patch) if chat_patch else latest_chat

        world_graph = db.get_world_graph(chat_id)
        return {
            "turn_updates": turn_updates,
            "chat_patch": chat_patch,
            "chat": updated_chat or latest_chat,
            "characters": db.list_characters(chat_id),
            "world_graph": world_graph,
        }
