from __future__ import annotations

import asyncio
import json
import re
import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse

from ..auth import verify_password
from ..config import Settings
from ..gemini_cli_engine import (
    SERVICE_DEFAULT_MODEL,
    SUPPORTED_API_SERVICES,
    SUPPORTED_API_SERVICE_IDS,
    SUPPORTED_API_SERVICE_MAP,
    active_gemini_user_ctx,
    get_service_meta,
    mask_api_key,
    validate_api_key,
    validate_model_id,
    validate_proxy_url,
    validate_service_id,
)
from ..mailer import is_smtp_configured, send_verification_code
from ..queue_manager import QueueFullError
from ..schemas import *  # noqa: F401,F403
from ..story_engine import (
    analyze_story_turn,
    build_story_system_prompt,
    enhance_story_setup,
    extract_story_from_import,
    format_story_user_message,
    has_story_meta_leak,
    normalize_character_tag,
    sanitize_story_output,
    strip_echoed_prefix,
    validate_story_response,
    generate_graph_entity,
    generate_structure_type_with_ai,
    generate_wizard_suggestions,
    narrate_graph_changes,
    regenerate_characters_and_opening,
    relationship_label_for,
    summarize_story_chunk,
)
from ..story_importer import (fetch_chatgpt_share_url, parse_import_payload, validate_chatgpt_share_url)
from ..web_search import (format_search_context, search_web)
from .deps import (
    AUTO_SUMMARIZE_THRESHOLD,
    CURRENT_LEGAL_VERSION,
    AppContext,
    RECENT_STORY_WINDOW,
    SESSION_COOKIE,
    STORY_TURN_MAX_TOKENS,
    auto_title,
    is_https,
    normalize_email as _normalize_email,
    validate_password as _validate_password,
)

def build_chats_router(ctx: AppContext) -> APIRouter:
    router = APIRouter()
    cfg = ctx.cfg
    db = ctx.db
    llm = ctx.llm
    gen_queue = ctx.gen_queue
    llama_mgr = ctx.llama_mgr
    gemini_cli_mgr = ctx.gemini_cli_mgr
    logic_llm = ctx.logic_llm
    model_router = ctx.model_router
    world_worker = ctx.world_worker
    get_current_user = ctx.get_current_user
    _client_ip = ctx.client_ip
    _check_rate_limit = ctx.check_rate_limit
    _is_direct_localhost = ctx.is_direct_localhost
    _require_localhost = ctx.require_localhost
    _bind_user_gemini_context = ctx.bind_user_gemini_context
    _set_session_cookie = ctx.set_session_cookie

    # ---------- Chats ----------

    @router.post("/api/chats/import-parse")
    async def import_parse(
        body: ImportParseRequest,
        _: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        convs = parse_import_payload(body.content, filename=body.filename)
        if not convs:
            raise HTTPException(
                status_code=400,
                detail="Не удалось распознать сообщения. Поддерживаются экспорт ChatGPT (conversations.json / chat.html), JSON, TXT и Markdown.",
            )
        summary = []
        for idx, c in enumerate(convs[:200]):
            msgs = c["messages"]
            user_cnt = sum(1 for m in msgs if m["role"] == "user")
            asst_cnt = sum(1 for m in msgs if m["role"] == "assistant")
            preview = (msgs[0]["content"][:110] + "…") if msgs and len(msgs[0]["content"]) > 110 else (msgs[0]["content"] if msgs else "")
            summary.append(
                {
                    "index": idx,
                    "title": c["title"],
                    "message_count": len(msgs),
                    "user_count": user_cnt,
                    "assistant_count": asst_cnt,
                    "preview": preview,
                }
            )
        return {"conversations": summary, "total": len(convs)}

    @router.post("/api/chats/import-url")
    async def import_story_from_url(
        body: ImportUrlRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        del user
        try:
            convs = await fetch_chatgpt_share_url(body.url)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        summary = []
        for idx, c in enumerate(convs):
            msgs = c["messages"]
            user_cnt = sum(1 for m in msgs if m["role"] == "user")
            asst_cnt = sum(1 for m in msgs if m["role"] == "assistant")
            preview = msgs[0]["content"][:180] if msgs else ""
            summary.append(
                {
                    "index": idx,
                    "title": c["title"],
                    "message_count": len(msgs),
                    "user_count": user_cnt,
                    "assistant_count": asst_cnt,
                    "preview": preview,
                }
            )
        # Возвращаем нормализованный JSON, чтобы его можно было сразу передать в /api/chats/import-story
        import json as _json

        normalized_payload = _json.dumps(
            [{"title": c["title"], "messages": c["messages"]} for c in convs],
            ensure_ascii=False,
        )
        return {
            "conversations": summary,
            "total": len(convs),
            "normalized_content": normalized_payload,
            "filename": "chatgpt-share.json",
        }

    @router.post("/api/chats/import-story", status_code=201)
    async def import_story(
        body: ImportStoryRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        convs = parse_import_payload(body.content, filename=body.filename)
        if not convs:
            raise HTTPException(
                status_code=400,
                detail="Не удалось распознать сообщения для импорта.",
            )
        if body.conversation_index >= len(convs):
            raise HTTPException(status_code=400, detail="Выбранный диалог не найден в файле.")

        chosen = convs[body.conversation_index]
        raw_messages = chosen["messages"][-400:]  # Защита от гигантских файлов
        if not raw_messages:
            raise HTTPException(status_code=400, detail="В выбранном диалоге нет текстовых сообщений.")

        final_title = body.title.strip() or chosen.get("title") or "Импортированная история"
        world_setting = chosen.get("world_setting") or ""
        protagonist_profile = chosen.get("protagonist_profile") or ""
        current_scene = chosen.get("current_scene") or ""
        story_summary = chosen.get("story_summary") or ""
        extracted_chars = list(chosen.get("characters") or [])

        analyzed = False
        warning = ""

        if body.analyze_with_ai and not (world_setting and extracted_chars):
            try:
                ai_data = await extract_story_from_import(
                    logic_llm,
                    raw_messages,
                    existing_title=final_title,
                    protagonist_orientation=body.protagonist_orientation,
                )
                if not body.title.strip() and ai_data.get("title"):
                    final_title = ai_data["title"]
                if not world_setting and ai_data.get("world_setting"):
                    world_setting = ai_data["world_setting"]
                if not protagonist_profile and ai_data.get("protagonist_profile"):
                    protagonist_profile = ai_data["protagonist_profile"]
                if not current_scene and ai_data.get("current_scene"):
                    current_scene = ai_data["current_scene"]
                if not story_summary and ai_data.get("story_summary"):
                    story_summary = ai_data["story_summary"]
                if not extracted_chars and ai_data.get("characters"):
                    extracted_chars = ai_data["characters"]
                analyzed = True
            except Exception as exc:
                warning = f"Переписка импортирована, но автоанализ модели не выполнен ({exc}). Вы можете сжать хронику позже в панели «Сюжет»."

        chat = db.create_chat(
            user_id=user["id"],
            title=final_title[:120],
            system_prompt=cfg.default_system_prompt,
            story_mode=True,
            enable_thinking=False,
            story_tracker=True,
            world_setting=world_setting[:6000],
            protagonist_profile=protagonist_profile[:3000],
            protagonist_orientation=body.protagonist_orientation,
        )

        saved_messages = []
        for m in raw_messages:
            saved_messages.append(
                db.add_message(chat["id"], m["role"], m["content"][:32000])
            )

        update_kwargs: dict[str, Any] = {}
        if story_summary:
            summarized_until = 0
            if len(saved_messages) > RECENT_STORY_WINDOW:
                summarized_until = saved_messages[-RECENT_STORY_WINDOW - 1]["id"]
            update_kwargs["story_summary"] = story_summary[:6000]
            update_kwargs["summarized_until_msg_id"] = summarized_until
        if current_scene:
            update_kwargs["current_scene"] = current_scene[:2000]
        if update_kwargs:
            db.update_chat(chat["id"], user["id"], **update_kwargs)

        for ch in extracted_chars[:10]:
            if not isinstance(ch, dict) or not str(ch.get("name") or "").strip():
                continue
            ch_tag = str(ch.get("tag") or "").strip() or None
            if ch_tag == "protagonist":
                rel = 0
                rel_label = ""
            else:
                try:
                    rel = int(ch.get("relationship", 50))
                except (TypeError, ValueError):
                    rel = 50
                rel = max(0, min(100, rel))
                rel_label = relationship_label_for(rel)
            db.upsert_character(
                chat["id"],
                name=str(ch.get("name")).strip()[:60],
                role=str(ch.get("role") or "").strip()[:120],
                mood=str(ch.get("mood") or "").strip()[:60],
                relationship=rel,
                relationship_label=rel_label,
                tag=ch_tag,
                traits=ch.get("traits") if isinstance(ch.get("traits"), list) else [],
                notes=str(ch.get("notes") or "").strip()[:500],
            )

        fresh_chat = db.get_chat(chat["id"], user["id"]) or chat
        chars = db.list_characters(chat["id"])
        return {
            "chat": fresh_chat,
            "messages": saved_messages,
            "characters": chars,
            "imported_count": len(saved_messages),
            "analyzed": analyzed,
            "warning": warning,
        }

    @router.get("/api/chats")
    async def list_chats(
        user: dict[str, Any] = Depends(get_current_user),
    ) -> list[dict[str, Any]]:
        return db.list_chats(user["id"])

    @router.post("/api/chats", status_code=201)
    async def create_chat(
        body: CreateChatRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        prompt = (
            body.system_prompt
            if body.system_prompt is not None
            else cfg.default_system_prompt
        )
        return db.create_chat(
            user_id=user["id"],
            title=body.title,
            system_prompt=prompt,
            story_mode=body.story_mode,
            enable_thinking=body.enable_thinking,
            story_tracker=body.story_tracker,
            world_setting=body.world_setting,
            protagonist_profile=body.protagonist_profile,
            protagonist_orientation=body.protagonist_orientation,
            temperature=body.temperature,
            max_tokens=body.max_tokens,
            turn_frequency=body.turn_frequency,
            story_engine_mode=body.story_engine_mode,
            auto_illustrate=body.auto_illustrate,
        )

    @router.get("/api/chats/{chat_id}")
    async def get_chat(
        chat_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        chat = db.get_chat(chat_id, user["id"])
        if not chat:
            raise HTTPException(status_code=404, detail="Чат не найден")
        world_graph = db.get_world_graph(chat_id)
        pending_image_jobs = (
            ctx.image_gen_mgr.list_pending_jobs(chat_id)
            if ctx.image_gen_mgr is not None
            else []
        )
        pending_video_jobs = (
            ctx.video_gen_mgr.list_pending_jobs(chat_id)
            if ctx.video_gen_mgr is not None
            else []
        )
        return {
            **chat,
            "messages": db.get_messages(chat_id),
            "characters": db.list_characters(chat_id),
            "world_graph": world_graph,
            "pending_image_jobs": pending_image_jobs,
            "pending_video_jobs": pending_video_jobs,
        }

    @router.patch("/api/chats/{chat_id}")
    async def update_chat(
        chat_id: str,
        body: UpdateChatRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        updated = db.update_chat(
            chat_id,
            user["id"],
            title=body.title,
            system_prompt=body.system_prompt,
            story_mode=body.story_mode,
            enable_thinking=body.enable_thinking,
            story_tracker=body.story_tracker,
            world_setting=body.world_setting,
            protagonist_profile=body.protagonist_profile,
            story_summary=body.story_summary,
            current_scene=body.current_scene,
            protagonist_orientation=body.protagonist_orientation,
            temperature=body.temperature,
            max_tokens=body.max_tokens,
            turn_frequency=body.turn_frequency,
            story_engine_mode=body.story_engine_mode,
            auto_illustrate=body.auto_illustrate,
        )
        if not updated:
            raise HTTPException(status_code=404, detail="Чат не найден")
        return updated

    @router.delete("/api/chats/{chat_id}")
    async def delete_chat(
        chat_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, bool]:
        deleted = db.delete_chat(chat_id, user["id"])
        if not deleted:
            raise HTTPException(status_code=404, detail="Чат не найден")
        if ctx.image_gen_mgr is not None:
            safe_chat = re.sub(r"[^a-zA-Z0-9_-]", "", str(chat_id)) or "chat"
            chat_img_dir = (ctx.image_gen_mgr.images_root / safe_chat).resolve()
            if ctx.image_gen_mgr.images_root.resolve() in chat_img_dir.parents and chat_img_dir.is_dir():
                shutil.rmtree(chat_img_dir, ignore_errors=True)
        return {"deleted": True}

    # ---------- Message Edit & Rollback ----------

    @router.patch("/api/chats/{chat_id}/messages/{message_id}")
    async def edit_message(
        chat_id: str,
        message_id: int,
        body: UpdateMessageRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        updated = db.update_message(chat_id, message_id, body.content.strip())
        if not updated:
            raise HTTPException(status_code=404, detail="Сообщение не найдено")
        return updated

    @router.delete("/api/chats/{chat_id}/messages/{message_id}")
    async def rollback_from_message(
        chat_id: str,
        message_id: int,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, int]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        deleted_count = db.delete_messages_from(chat_id, message_id)
        return {"deleted": deleted_count}

    @router.post("/api/chats/{chat_id}/opening-scene", status_code=201)
    async def add_opening_scene_message(
        chat_id: str,
        body: OpeningSceneRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        chat = db.get_chat(chat_id, user["id"])
        if not chat:
            raise HTTPException(status_code=404, detail="Чат не найден")
        return db.add_message(chat_id, "assistant", body.content.strip())


    @router.get("/api/chats/{chat_id}/snapshots")
    async def list_chat_snapshots(
        chat_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> list[dict[str, Any]]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        return db.list_story_snapshots(chat_id)

    @router.post("/api/chats/{chat_id}/snapshots/{snapshot_id}/restore")
    async def restore_chat_snapshot(
        chat_id: str,
        snapshot_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        ok = db.restore_story_snapshot(chat_id, user["id"], snapshot_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Снимок состояния не найден")
        return {"restored": True, "chat_id": chat_id}

    @router.post("/api/chats/{chat_id}/snapshots/{snapshot_id}/branch", status_code=201)
    async def branch_chat_snapshot(
        chat_id: str,
        snapshot_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not db.get_chat(chat_id, user["id"]):
            raise HTTPException(status_code=404, detail="Чат не найден")
        branched = db.branch_from_story_snapshot(chat_id, user["id"], snapshot_id)
        if not branched:
            raise HTTPException(status_code=404, detail="Снимок состояния не найден")
        return branched

    @router.get("/api/chats/{chat_id}/export-backup")
    async def export_chat_backup(
        chat_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        backup = db.export_story_backup(chat_id, user["id"])
        if not backup:
            raise HTTPException(status_code=404, detail="Чат не найден")
        return backup

    @router.post("/api/chats/import-backup", status_code=201)
    async def import_chat_backup(
        request: Request,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        try:
            payload = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="Некорректный JSON-файл бэкапа")
        if not isinstance(payload, dict) or payload.get("format") != "lust_love_backup_v1":
            raise HTTPException(status_code=400, detail="Неподдерживаемый формат бэкапа (ожидается lust_love_backup_v1)")
        return db.import_story_backup(user["id"], payload)


    return router
