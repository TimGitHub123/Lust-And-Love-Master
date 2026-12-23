from __future__ import annotations

import json
import re
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from ..auth import generate_session_token, hash_password, hash_session_token, verify_password
from ..crypto import data_crypto, decrypt_text, encrypt_text

CURRENT_LEGAL_VERSION = "1.0"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


class ChatsRepoMixin:
    # ---------- Per-User Chats & Messages ----------

    @staticmethod
    def _row_to_chat(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        for field in ("title", "system_prompt", "world_setting", "protagonist_profile", "story_summary", "current_scene"):
            if field in d and isinstance(d[field], str):
                d[field] = decrypt_text(d[field])
        d["story_mode"] = bool(d.get("story_mode", 0))
        d["enable_thinking"] = bool(d.get("enable_thinking", 0))
        d["story_tracker"] = bool(d.get("story_tracker", 1))
        d["auto_illustrate"] = bool(d.get("auto_illustrate", 1))
        if d.get("turn_frequency") not in {"auto", "frequent", "balanced", "rare"}:
            d["turn_frequency"] = "auto"
        if d.get("story_engine_mode") not in {"auto", "local_director", "local_only"}:
            d["story_engine_mode"] = "local_director"
        d["current_scene"] = d.get("current_scene") or ""
        if d.get("protagonist_orientation") not in {"men", "women", "all"}:
            d["protagonist_orientation"] = "men"
        return d

    @staticmethod
    def _row_to_message(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        if isinstance(d.get("content"), str):
            d["content"] = decrypt_text(d["content"])
        if isinstance(d.get("image_prompt"), str):
            d["image_prompt"] = decrypt_text(d["image_prompt"])
        if isinstance(d.get("video_prompt"), str):
            d["video_prompt"] = decrypt_text(d["video_prompt"])
        d.setdefault("video_url", "")
        d.setdefault("video_prompt", "")
        d.setdefault("model_name", "")
        return d

    def list_chats(self, user_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    c.id,
                    c.user_id,
                    c.title,
                    c.system_prompt,
                    c.story_mode,
                    c.enable_thinking,
                    c.story_tracker,
                    c.world_setting,
                    c.protagonist_profile,
                    c.story_summary,
                    c.current_scene,
                    c.protagonist_orientation,
                    c.summarized_until_msg_id,
                    c.temperature,
                    c.max_tokens,
                    c.turn_frequency,
                    c.story_engine_mode,
                    c.auto_illustrate,
                    c.created_at,
                    c.updated_at,
                    COUNT(m.id) AS message_count
                FROM chats c
                LEFT JOIN messages m ON m.chat_id = c.id
                WHERE c.user_id = ?
                GROUP BY c.id
                ORDER BY c.updated_at DESC
                """,
                (user_id,),
            ).fetchall()
            return [self._row_to_chat(row) for row in rows]

    def create_chat(
        self,
        user_id: str,
        title: str,
        system_prompt: str,
        *,
        story_mode: bool = False,
        enable_thinking: bool = False,
        story_tracker: bool = True,
        world_setting: str = "",
        protagonist_profile: str = "",
        temperature: float | None = None,
        max_tokens: int | None = None,
        turn_frequency: str = "auto",
        story_engine_mode: str = "local_director",
        auto_illustrate: bool = True,
        protagonist_orientation: str = "men",
    ) -> dict[str, Any]:
        chat_id = uuid.uuid4().hex
        now = _iso(_utc_now())
        clean_title = title.strip() or ("Новая история" if story_mode else "Новый чат")
        clean_freq = turn_frequency if turn_frequency in {"auto", "frequent", "balanced", "rare"} else "auto"
        clean_engine = story_engine_mode if story_engine_mode in {"auto", "local_director", "local_only"} else "local_director"
        clean_orient = protagonist_orientation if protagonist_orientation in {"men", "women", "all"} else "men"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO chats (
                    id, user_id, title, system_prompt, story_mode, enable_thinking, story_tracker,
                    world_setting, protagonist_profile, story_summary, current_scene, protagonist_orientation,
                    summarized_until_msg_id, temperature, max_tokens, turn_frequency, story_engine_mode,
                    auto_illustrate, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '', '', ?, 0, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    chat_id,
                    user_id,
                    encrypt_text(clean_title),
                    encrypt_text(system_prompt),
                    1 if story_mode else 0,
                    1 if enable_thinking else 0,
                    1 if story_tracker else 0,
                    encrypt_text(world_setting),
                    encrypt_text(protagonist_profile),
                    clean_orient,
                    temperature,
                    max_tokens,
                    clean_freq,
                    clean_engine,
                    1 if auto_illustrate else 0,
                    now,
                    now,
                ),
            )
        return {
            "id": chat_id,
            "user_id": user_id,
            "title": clean_title,
            "system_prompt": system_prompt,
            "story_mode": story_mode,
            "enable_thinking": enable_thinking,
            "story_tracker": story_tracker,
            "world_setting": world_setting,
            "protagonist_profile": protagonist_profile,
            "story_summary": "",
            "current_scene": "",
            "protagonist_orientation": clean_orient,
            "summarized_until_msg_id": 0,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "turn_frequency": clean_freq,
            "story_engine_mode": clean_engine,
            "auto_illustrate": bool(auto_illustrate),
            "created_at": now,
            "updated_at": now,
            "message_count": 0,
        }

    def get_chat(self, chat_id: str, user_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    id, user_id, title, system_prompt, story_mode, enable_thinking, story_tracker,
                    world_setting, protagonist_profile, story_summary, current_scene, protagonist_orientation,
                    summarized_until_msg_id, temperature, max_tokens, turn_frequency, story_engine_mode,
                    auto_illustrate, created_at, updated_at
                FROM chats
                WHERE id = ? AND user_id = ?
                """,
                (chat_id, user_id),
            ).fetchone()
            return self._row_to_chat(row) if row else None

    def update_chat(
        self,
        chat_id: str,
        user_id: str,
        *,
        title: str | None = None,
        system_prompt: str | None = None,
        story_mode: bool | None = None,
        enable_thinking: bool | None = None,
        story_tracker: bool | None = None,
        world_setting: str | None = None,
        protagonist_profile: str | None = None,
        story_summary: str | None = None,
        current_scene: str | None = None,
        protagonist_orientation: str | None = None,
        summarized_until_msg_id: int | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        turn_frequency: str | None = None,
        story_engine_mode: str | None = None,
        auto_illustrate: bool | None = None,
    ) -> dict[str, Any] | None:
        chat = self.get_chat(chat_id, user_id)
        if not chat:
            return None
        new_title = title.strip() if title is not None and title.strip() else chat["title"]
        new_prompt = system_prompt if system_prompt is not None else chat["system_prompt"]
        new_story_mode = (1 if story_mode else 0) if story_mode is not None else (1 if chat["story_mode"] else 0)
        new_thinking = (1 if enable_thinking else 0) if enable_thinking is not None else (1 if chat.get("enable_thinking") else 0)
        new_tracker = (1 if story_tracker else 0) if story_tracker is not None else (1 if chat.get("story_tracker", True) else 0)
        new_world = world_setting if world_setting is not None else chat["world_setting"]
        new_protag = protagonist_profile if protagonist_profile is not None else chat["protagonist_profile"]
        new_summary = story_summary if story_summary is not None else chat["story_summary"]
        new_scene = current_scene if current_scene is not None else (chat.get("current_scene") or "")
        new_orient = (
            protagonist_orientation
            if protagonist_orientation in {"men", "women", "all"}
            else (chat.get("protagonist_orientation") or "men")
        )
        new_sum_id = (
            summarized_until_msg_id
            if summarized_until_msg_id is not None
            else chat["summarized_until_msg_id"]
        )
        new_temp = temperature if temperature is not None else chat.get("temperature")
        new_max_tokens = max_tokens if max_tokens is not None else chat.get("max_tokens")
        new_freq = (
            turn_frequency
            if turn_frequency in {"auto", "frequent", "balanced", "rare"}
            else (chat.get("turn_frequency") or "auto")
        )
        new_engine = (
            story_engine_mode
            if story_engine_mode in {"auto", "local_director", "local_only"}
            else (chat.get("story_engine_mode") or "local_director")
        )
        new_auto_illustrate = (
            (1 if auto_illustrate else 0)
            if auto_illustrate is not None
            else (1 if chat.get("auto_illustrate", True) else 0)
        )
        now = _iso(_utc_now())
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE chats
                SET title = ?, system_prompt = ?, story_mode = ?, enable_thinking = ?, story_tracker = ?,
                    world_setting = ?, protagonist_profile = ?,
                    story_summary = ?, current_scene = ?, protagonist_orientation = ?, summarized_until_msg_id = ?,
                    temperature = ?, max_tokens = ?, turn_frequency = ?, story_engine_mode = ?, auto_illustrate = ?,
                    updated_at = ?
                WHERE id = ? AND user_id = ?
                """,
                (
                    encrypt_text(new_title),
                    encrypt_text(new_prompt),
                    new_story_mode,
                    new_thinking,
                    new_tracker,
                    encrypt_text(new_world),
                    encrypt_text(new_protag),
                    encrypt_text(new_summary),
                    encrypt_text(new_scene),
                    new_orient,
                    new_sum_id,
                    new_temp,
                    new_max_tokens,
                    new_freq,
                    new_engine,
                    new_auto_illustrate,
                    now,
                    chat_id,
                    user_id,
                ),
            )
        return self.get_chat(chat_id, user_id)

    def delete_chat(self, chat_id: str, user_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM chats WHERE id = ? AND user_id = ?",
                (chat_id, user_id),
            )
            return cur.rowcount > 0

    def get_messages(self, chat_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, chat_id, role, content, message_type, image_url, image_prompt, video_url, video_prompt, model_name, created_at
                FROM messages
                WHERE chat_id = ?
                ORDER BY id ASC
                """,
                (chat_id,),
            ).fetchall()
            return [self._row_to_message(row) for row in rows]

    def add_message(
        self,
        chat_id: str,
        role: str,
        content: str,
        *,
        message_type: str = "normal",
        model_name: str = "",
    ) -> dict[str, Any]:
        now = _iso(_utc_now())
        clean_type = message_type if message_type in {"normal", "action", "speech", "director"} else "normal"
        clean_model = str(model_name or "").strip()[:120]
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO messages (chat_id, role, content, message_type, model_name, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (chat_id, role, encrypt_text(content), clean_type, clean_model, now),
            )
            conn.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now, chat_id))
            msg_id = cur.lastrowid
        return {
            "id": msg_id,
            "chat_id": chat_id,
            "role": role,
            "content": content,
            "message_type": clean_type,
            "image_url": "",
            "image_prompt": "",
            "video_url": "",
            "video_prompt": "",
            "model_name": clean_model,
            "created_at": now,
        }

    def update_message(self, chat_id: str, message_id: int, content: str) -> dict[str, Any] | None:
        now = _iso(_utc_now())
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE messages SET content = ? WHERE id = ? AND chat_id = ?",
                (encrypt_text(content), message_id, chat_id),
            )
            if cur.rowcount == 0:
                return None
            conn.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now, chat_id))
            row = conn.execute(
                "SELECT id, chat_id, role, content, message_type, image_url, image_prompt, video_url, video_prompt, model_name, created_at FROM messages WHERE id = ?",
                (message_id,),
            ).fetchone()
            return self._row_to_message(row) if row else None

    def get_message_by_id(self, chat_id: str, message_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, chat_id, role, content, message_type, image_url, image_prompt, video_url, video_prompt, created_at FROM messages WHERE id = ? AND chat_id = ?",
                (message_id, chat_id),
            ).fetchone()
            return self._row_to_message(row) if row else None

    def update_message_image(
        self,
        chat_id: str,
        message_id: int,
        image_url: str,
        image_prompt: str = "",
    ) -> dict[str, Any] | None:
        now = _iso(_utc_now())
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE messages SET image_url = ?, image_prompt = ? WHERE id = ? AND chat_id = ?",
                (image_url, encrypt_text(image_prompt[:2000]), message_id, chat_id),
            )
            if cur.rowcount == 0:
                return None
            conn.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now, chat_id))
            row = conn.execute(
                "SELECT id, chat_id, role, content, message_type, image_url, image_prompt, video_url, video_prompt, created_at FROM messages WHERE id = ?",
                (message_id,),
            ).fetchone()
            return self._row_to_message(row) if row else None

    def update_message_video(
        self,
        chat_id: str,
        message_id: int,
        video_url: str,
        video_prompt: str = "",
    ) -> dict[str, Any] | None:
        now = _iso(_utc_now())
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE messages SET video_url = ?, video_prompt = ? WHERE id = ? AND chat_id = ?",
                (video_url, encrypt_text(video_prompt[:2000]), message_id, chat_id),
            )
            if cur.rowcount == 0:
                return None
            conn.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now, chat_id))
            row = conn.execute(
                "SELECT id, chat_id, role, content, message_type, image_url, image_prompt, video_url, video_prompt, created_at FROM messages WHERE id = ?",
                (message_id,),
            ).fetchone()
            return self._row_to_message(row) if row else None

    def delete_messages_from(self, chat_id: str, message_id: int) -> int:
        """Удаляет указанное сообщение и все последующие (откат сцены)."""
        now = _iso(_utc_now())
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM messages WHERE chat_id = ? AND id >= ?",
                (chat_id, message_id),
            )
            conn.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now, chat_id))
            return cur.rowcount


    # ---------- Snapshots (Checkpoints / Branching) & Full Backup (v3.2.0) ----------

    def _capture_world_state_dict(self, chat_id: str, user_id: str) -> dict[str, Any]:
        chat = self.get_chat(chat_id, user_id) or {}
        return {
            "world_setting": chat.get("world_setting", ""),
            "protagonist_profile": chat.get("protagonist_profile", ""),
            "story_summary": chat.get("story_summary", ""),
            "current_scene": chat.get("current_scene", ""),
            "summarized_until_msg_id": int(chat.get("summarized_until_msg_id") or 0),
            "characters": self.list_characters(chat_id),
            "character_edges": self.list_character_edges(chat_id),
            "locations": self.list_locations(chat_id),
            "location_edges": self.list_location_edges(chat_id),
            "clock": self.get_story_clock(chat_id),
            "secrets": self.list_story_secrets(chat_id),
            "plot_threads": self.list_plot_threads(chat_id),
            "items": self.list_story_items(chat_id),
            "episodes": self.list_story_episodes(chat_id, limit=60),
        }

    def _apply_world_state_dict(self, chat_id: str, user_id: str, snap: dict[str, Any]) -> None:
        """Атомарно заменяет состояние мира чата данными из снимка или бэкапа."""
        self.update_chat(
            chat_id,
            user_id,
            world_setting=str(snap.get("world_setting") or ""),
            protagonist_profile=str(snap.get("protagonist_profile") or ""),
            story_summary=str(snap.get("story_summary") or ""),
            current_scene=str(snap.get("current_scene") or ""),
            summarized_until_msg_id=int(snap.get("summarized_until_msg_id") or 0),
        )
        with self._connect() as conn:
            for tbl in (
                "characters",
                "character_edges",
                "story_locations",
                "story_location_edges",
                "story_clocks",
                "story_secrets",
                "story_plot_threads",
                "story_items",
                "story_episodes",
            ):
                conn.execute(f"DELETE FROM {tbl} WHERE chat_id = ?", (chat_id,))

        for ch in snap.get("characters") or []:
            if not isinstance(ch, dict) or not ch.get("name"):
                continue
            self.upsert_character(
                chat_id,
                name=ch["name"],
                tag=ch.get("tag", "other"),
                role=ch.get("role", ""),
                mood=ch.get("mood", ""),
                relationship=int(ch.get("relationship", 50)),
                relationship_label=ch.get("relationship_label", ""),
                traits=ch.get("traits") or [],
                notes=ch.get("notes", ""),
                is_alive=ch.get("is_alive", True),
                location_name=ch.get("location_name", ""),
                appearance=ch.get("appearance", ""),
                outfit=ch.get("outfit", ""),
                hairstyle=ch.get("hairstyle", ""),
                physical_state=ch.get("physical_state", ""),
            )
        for edge in snap.get("character_edges") or []:
            if isinstance(edge, dict) and edge.get("source_name") and edge.get("target_name"):
                self.upsert_character_edge(
                    chat_id,
                    source_name=edge["source_name"],
                    target_name=edge["target_name"],
                    weight=int(edge.get("weight", 50)),
                    relation_label=edge.get("relation_label", ""),
                    notes=edge.get("notes", ""),
                )
        for loc in snap.get("locations") or []:
            if isinstance(loc, dict) and loc.get("name"):
                self.upsert_location(
                    chat_id,
                    name=loc["name"],
                    description=loc.get("description", ""),
                    atmosphere=loc.get("atmosphere", ""),
                )
        for le in snap.get("location_edges") or []:
            if isinstance(le, dict) and le.get("from_location") and le.get("to_location"):
                self.upsert_location_edge(
                    chat_id,
                    from_location=le["from_location"],
                    to_location=le["to_location"],
                    travel_note=le.get("travel_note", ""),
                )
        clk = snap.get("clock")
        if isinstance(clk, dict) and clk:
            self.upsert_story_clock(
                chat_id,
                day_number=clk.get("day_number"),
                weekday=clk.get("weekday"),
                time_of_day=clk.get("time_of_day"),
                exact_time=clk.get("exact_time"),
                weather=clk.get("weather"),
                season=clk.get("season"),
            )
        for sec in snap.get("secrets") or []:
            if isinstance(sec, dict) and sec.get("fact"):
                self.upsert_story_secret(
                    chat_id,
                    fact=sec["fact"],
                    known_by=sec.get("known_by") or [],
                    hidden_from=sec.get("hidden_from") or [],
                )
        for th in snap.get("plot_threads") or []:
            if isinstance(th, dict) and th.get("title"):
                self.upsert_plot_thread(
                    chat_id,
                    title=th["title"],
                    status=th.get("status", "active"),
                    deadline_day=th.get("deadline_day", ""),
                    involved_characters=th.get("involved_characters") or [],
                    next_beat=th.get("next_beat", ""),
                )
        for it in snap.get("items") or []:
            if isinstance(it, dict) and it.get("name"):
                self.upsert_story_item(
                    chat_id,
                    name=it["name"],
                    owner_type=it.get("owner_type", "character"),
                    owner_name=it.get("owner_name", ""),
                    state=it.get("state", ""),
                    significance=it.get("significance", ""),
                )
        # Preserve chronological order for episodes
        for ep in reversed(snap.get("episodes") or []):
            if isinstance(ep, dict) and ep.get("summary"):
                self.add_story_episode(
                    chat_id,
                    summary=ep["summary"],
                    day_number=int(ep.get("day_number") or 1),
                    location_name=ep.get("location_name", ""),
                    participants=ep.get("participants") or [],
                    tags=ep.get("tags") or [],
                )

    def create_story_snapshot(
        self,
        chat_id: str,
        user_id: str,
        message_id: int,
        label: str = "",
    ) -> dict[str, Any]:
        snap = self._capture_world_state_dict(chat_id, user_id)
        sid = str(uuid.uuid4())
        now = _iso(_utc_now())
        clean_label = (label or "").strip()[:120]
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO story_snapshots (id, chat_id, message_id, label, snapshot_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    sid,
                    chat_id,
                    int(message_id or 0),
                    encrypt_text(clean_label),
                    encrypt_text(json.dumps(snap, ensure_ascii=False)),
                    now,
                ),
            )
            # Keep at most 40 latest snapshots per chat to stay lean
            conn.execute(
                """
                DELETE FROM story_snapshots
                WHERE chat_id = ? AND id NOT IN (
                    SELECT id FROM story_snapshots WHERE chat_id = ? ORDER BY created_at DESC LIMIT 40
                )
                """,
                (chat_id, chat_id),
            )
        return {
            "id": sid,
            "chat_id": chat_id,
            "message_id": int(message_id or 0),
            "label": clean_label,
            "created_at": now,
        }

    def list_story_snapshots(self, chat_id: str, limit: int = 20) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, chat_id, message_id, label, created_at
                FROM story_snapshots
                WHERE chat_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (chat_id, max(1, min(40, limit))),
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "chat_id": r["chat_id"],
                    "message_id": int(r["message_id"] or 0),
                    "label": decrypt_text(r["label"] or ""),
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def restore_story_snapshot(self, chat_id: str, user_id: str, snapshot_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM story_snapshots WHERE id = ? AND chat_id = ?",
                (snapshot_id, chat_id),
            ).fetchone()
            if not row:
                return False
            snap = json.loads(decrypt_text(row["snapshot_json"]))
            msg_id = int(row["message_id"] or 0)
            if msg_id > 0:
                conn.execute(
                    "DELETE FROM messages WHERE chat_id = ? AND id > ?",
                    (chat_id, msg_id),
                )
                conn.execute(
                    "DELETE FROM story_snapshots WHERE chat_id = ? AND message_id > ?",
                    (chat_id, msg_id),
                )
        self._apply_world_state_dict(chat_id, user_id, snap)
        return True

    def branch_from_story_snapshot(
        self,
        chat_id: str,
        user_id: str,
        snapshot_id: str,
        new_title: str = "",
    ) -> dict[str, Any] | None:
        orig_chat = self.get_chat(chat_id, user_id)
        if not orig_chat:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM story_snapshots WHERE id = ? AND chat_id = ?",
                (snapshot_id, chat_id),
            ).fetchone()
            if not row:
                return None
            snap = json.loads(decrypt_text(row["snapshot_json"]))
            msg_id = int(row["message_id"] or 0)
            msgs = conn.execute(
                "SELECT role, content, message_type FROM messages WHERE chat_id = ? AND id <= ? ORDER BY id ASC",
                (chat_id, msg_id if msg_id > 0 else 10**12),
            ).fetchall()

        branch_title = (new_title or f"{orig_chat['title']} (развилка)").strip()[:120]
        new_chat = self.create_chat(
            user_id,
            title=branch_title,
            system_prompt=orig_chat.get("system_prompt", ""),
            story_mode=bool(orig_chat.get("story_mode", True)),
            world_setting=str(snap.get("world_setting") or ""),
            protagonist_profile=str(snap.get("protagonist_profile") or ""),
            protagonist_orientation=orig_chat.get("protagonist_orientation", "men"),
            turn_frequency=orig_chat.get("turn_frequency", "auto"),
            story_engine_mode=orig_chat.get("story_engine_mode", "local_director"),
            auto_illustrate=bool(orig_chat.get("auto_illustrate", True)),
        )
        new_cid = new_chat["id"]
        for m in msgs:
            self.add_message(new_cid, m["role"], decrypt_text(m["content"]), message_type=m["message_type"] or "normal")
        self._apply_world_state_dict(new_cid, user_id, snap)
        return self.get_chat(new_cid, user_id)

    def export_story_backup(self, chat_id: str, user_id: str) -> dict[str, Any] | None:
        chat = self.get_chat(chat_id, user_id)
        if not chat:
            return None
        msgs = self.get_messages(chat_id)
        snap = self._capture_world_state_dict(chat_id, user_id)
        return {
            "format": "lust_love_backup_v1",
            "exported_at": _iso(_utc_now()),
            "chat": {
                "title": chat.get("title", "История"),
                "system_prompt": chat.get("system_prompt", ""),
                "story_mode": bool(chat.get("story_mode", True)),
                "protagonist_orientation": chat.get("protagonist_orientation", "men"),
                "turn_frequency": chat.get("turn_frequency", "auto"),
                "story_engine_mode": chat.get("story_engine_mode", "local_director"),
                "auto_illustrate": bool(chat.get("auto_illustrate", True)),
                "temperature": chat.get("temperature"),
                "max_tokens": chat.get("max_tokens"),
                "enable_thinking": bool(chat.get("enable_thinking", False)),
            },
            "messages": [
                {
                    "role": m["role"],
                    "content": m["content"],
                    "message_type": m.get("message_type") or "normal",
                }
                for m in msgs
            ],
            "world_state": snap,
        }

    def import_story_backup(self, user_id: str, backup: dict[str, Any]) -> dict[str, Any]:
        c_meta = backup.get("chat") or {}
        ws = backup.get("world_state") or {}
        title = str(c_meta.get("title") or "Восстановленная история").strip()[:120]
        new_chat = self.create_chat(
            user_id,
            title=title,
            system_prompt=str(c_meta.get("system_prompt") or ""),
            story_mode=bool(c_meta.get("story_mode", True)),
            world_setting=str(ws.get("world_setting") or ""),
            protagonist_profile=str(ws.get("protagonist_profile") or ""),
            protagonist_orientation=str(c_meta.get("protagonist_orientation") or "men"),
            turn_frequency=str(c_meta.get("turn_frequency") or "auto"),
            story_engine_mode=str(c_meta.get("story_engine_mode") or "local_director"),
            auto_illustrate=bool(c_meta.get("auto_illustrate", True)),
        )
        new_cid = new_chat["id"]
        last_msg_id = 0
        for m in backup.get("messages") or []:
            if not isinstance(m, dict):
                continue
            role = m.get("role")
            content = str(m.get("content") or "")
            if role in ("user", "assistant") and content:
                added = self.add_message(new_cid, role, content, message_type=str(m.get("message_type") or "normal"))
                last_msg_id = int(added["id"])
        self._apply_world_state_dict(new_cid, user_id, ws)
        if last_msg_id > 0:
            self.create_story_snapshot(new_cid, user_id, last_msg_id, label="Импорт из бэкапа")
        return self.get_chat(new_cid, user_id)

    def _ensure_protagonist_edges(self, chat_id: str) -> None:
        """Гарантирует наличие рёбер [ГГ] ↔ каждый живой NPC (особенно для старых/импортированных историй)."""
        chars = self.list_characters(chat_id)
        protag = next((c for c in chars if c.get("tag") == "protagonist"), None)
        if not protag or not (protag.get("name") or "").strip():
            return
        p_name = protag["name"].strip()
        p_low = p_name.casefold()
        existing_edges = self.list_character_edges(chat_id)
        existing_pairs = {
            tuple(sorted(((e.get("source_name") or "").strip().casefold(), (e.get("target_name") or "").strip().casefold())))
            for e in existing_edges
        }
        for c in chars:
            if c.get("tag") == "protagonist" or not c.get("is_alive", True):
                continue
            cname = (c.get("name") or "").strip()
            if not cname:
                continue
            pair = tuple(sorted((p_low, cname.casefold())))
            if pair not in existing_pairs:
                self.upsert_character_edge(
                    chat_id,
                    source_name=p_name,
                    target_name=cname,
                    weight=int(c.get("relationship", 50)),
                    relation_label=c.get("relationship_label") or "",
                )
                existing_pairs.add(pair)

    def migrate_encrypt_all(self) -> dict[str, int]:
        """Шифрует на месте все старые открытые записи в таблицах chats, messages и story_snapshots."""
        stats = {"chats": 0, "messages": 0, "snapshots": 0}
        if not data_crypto.enabled:
            return stats
        with self._connect() as conn:
            chat_rows = conn.execute(
                "SELECT id, title, system_prompt, world_setting, protagonist_profile, story_summary, current_scene FROM chats"
            ).fetchall()
            for r in chat_rows:
                fields = ("title", "system_prompt", "world_setting", "protagonist_profile", "story_summary", "current_scene")
                updates: dict[str, str] = {}
                for f in fields:
                    val = r[f] or ""
                    if val and not data_crypto.is_encrypted_text(val):
                        updates[f] = encrypt_text(val)
                if updates:
                    set_sql = ", ".join(f"{k} = ?" for k in updates)
                    conn.execute(f"UPDATE chats SET {set_sql} WHERE id = ?", (*updates.values(), r["id"]))
                    stats["chats"] += 1

            msg_rows = conn.execute("SELECT id, content, image_prompt FROM messages").fetchall()
            for r in msg_rows:
                c_val = r["content"] or ""
                p_val = r["image_prompt"] or ""
                new_c = encrypt_text(c_val) if (c_val and not data_crypto.is_encrypted_text(c_val)) else c_val
                new_p = encrypt_text(p_val) if (p_val and not data_crypto.is_encrypted_text(p_val)) else p_val
                if new_c != c_val or new_p != p_val:
                    conn.execute("UPDATE messages SET content = ?, image_prompt = ? WHERE id = ?", (new_c, new_p, r["id"]))
                    stats["messages"] += 1

            snap_rows = conn.execute("SELECT id, label, snapshot_json FROM story_snapshots").fetchall()
            for r in snap_rows:
                l_val = r["label"] or ""
                j_val = r["snapshot_json"] or ""
                new_l = encrypt_text(l_val) if (l_val and not data_crypto.is_encrypted_text(l_val)) else l_val
                new_j = encrypt_text(j_val) if (j_val and not data_crypto.is_encrypted_text(j_val)) else j_val
                if new_l != l_val or new_j != j_val:
                    conn.execute("UPDATE story_snapshots SET label = ?, snapshot_json = ? WHERE id = ?", (new_l, new_j, r["id"]))
                    stats["snapshots"] += 1
        return stats

