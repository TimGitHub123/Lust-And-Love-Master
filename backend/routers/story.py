from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import base64
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from fastapi.responses import FileResponse, StreamingResponse

from ..auth import verify_password
from ..config import Settings
from ..crypto import read_decrypted_file, write_encrypted_file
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
    build_story_image_prompt,
    build_story_system_prompt,
    enhance_story_setup,
    extract_story_from_import,
    format_story_user_message,
    has_story_meta_leak,
    is_full_echo_reply,
    looks_like_api_refusal,
    normalize_character_tag,
    plan_story_turn,
    sanitize_story_output,
    should_route_story_to_local,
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

def build_story_router(ctx: AppContext) -> APIRouter:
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
    image_gen_mgr = ctx.image_gen_mgr
    video_gen_mgr = ctx.video_gen_mgr
    get_current_user = ctx.get_current_user
    _client_ip = ctx.client_ip
    _check_rate_limit = ctx.check_rate_limit
    _is_direct_localhost = ctx.is_direct_localhost
    _require_localhost = ctx.require_localhost
    _bind_user_gemini_context = ctx.bind_user_gemini_context
    _set_session_cookie = ctx.set_session_cookie

    @router.post("/api/story/wizard-options")
    async def story_wizard_options(
        _: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, list[str]]:
        try:
            return await generate_wizard_suggestions(logic_llm)
        except Exception:
            return {"plot_settings": [], "male_archetypes": []}

    async def _fetch_source_work_dossier(work_title: str) -> str:
        char_queries = [
            f"{work_title} главные персонажи герои список имена",
            f"{work_title} main characters list wiki",
        ]
        world_queries = [
            f"{work_title} сюжет мир сеттинг",
            f"{work_title} wiki setting plot",
        ]
        seen_urls: set[str] = set()

        async def _collect(queries: list[str], limit: int) -> list[str]:
            out: list[str] = []
            for q in queries:
                try:
                    res_list = await asyncio.wait_for(
                        asyncio.to_thread(
                            search_web,
                            q,
                            max_results=3,
                            proxy=cfg.search_proxy,
                            tavily_api_key=cfg.tavily_api_key,
                        ),
                        timeout=8.0,
                    )
                except Exception:
                    res_list = []
                for item in res_list or []:
                    url = str(item.get("url") or "").strip()
                    if url and url in seen_urls:
                        continue
                    if url:
                        seen_urls.add(url)
                    title_t = str(item.get("title") or "").strip()
                    body_t = str(item.get("snippet") or "").strip()
                    if body_t:
                        entry = f"- {title_t}: {body_t}" if title_t else f"- {body_t}"
                        out.append(entry[:550])
                    if len(out) >= limit:
                        break
                if len(out) >= limit:
                    break
            return out

        char_snips, world_snips = await asyncio.gather(
            _collect(char_queries, 3),
            _collect(world_queries, 3),
        )
        sections: list[str] = []
        if char_snips:
            sections.append("Каноничные персонажи:\n" + "\n".join(char_snips))
        if world_snips:
            sections.append("Мир и сюжет:\n" + "\n".join(world_snips))
        return "\n\n".join(sections)[:3200]

    @router.post("/api/chats/{chat_id}/enhance-story")
    async def enhance_chat_story(
        chat_id: str,
        body: EnhanceStoryRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        chat = db.get_chat(chat_id, user["id"])
        if not chat:
            raise HTTPException(status_code=404, detail="Чат не найден")
        if not chat["story_mode"]:
            raise HTTPException(
                status_code=400,
                detail="Мастер стартового промпта доступен только в режиме истории.",
            )
        source_work = (body.source_work or "").strip()
        source_work_context = ""
        if source_work:
            try:
                source_work_context = await asyncio.wait_for(
                    _fetch_source_work_dossier(source_work),
                    timeout=14.0,
                )
            except Exception:
                source_work_context = ""

        # При явном выборе произведения-источника не подмешиваем старый несвязанный мир/анкету из чата
        existing_world_arg = body.existing_world if source_work else (body.existing_world or chat.get("world_setting", ""))
        existing_protag_arg = body.existing_protagonist if source_work else (body.existing_protagonist or chat.get("protagonist_profile", ""))

        try:
            return await asyncio.wait_for(
                enhance_story_setup(
                    logic_llm,
                    body.idea,
                    source_work=source_work,
                    source_work_context=source_work_context,
                    existing_world=existing_world_arg,
                    existing_protagonist=existing_protag_arg,
                    plot_setting=body.plot_setting,
                    male_lead_archetype=body.male_lead_archetype,
                    initial_relations=body.initial_relations,
                    drama_level=body.drama_level,
                    romance_arc=body.romance_arc,
                    extra_wishes=body.extra_wishes,
                    protagonist_orientation=body.protagonist_orientation,
                    auto_generate_characters=body.auto_generate_characters,
                    manual_characters=body.manual_characters,
                ),
                timeout=95.0,
            )
        except asyncio.TimeoutError as exc:
            raise HTTPException(
                status_code=504,
                detail="Генерация завязки заняла слишком много времени (>95 с). Попробуйте ещё раз или проверьте соединение с Gemini API / локальной моделью.",
            ) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/api/chats/{chat_id}/refresh-story-details")
    async def refresh_story_details(
        chat_id: str,
        body: RefreshStoryDetailsRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        chat = db.get_chat(chat_id, user["id"])
        if not chat:
            raise HTTPException(status_code=404, detail="Чат не найден")
        source_work = (body.source_work or "").strip()
        source_work_context = ""
        if source_work:
            try:
                source_work_context = await asyncio.wait_for(
                    _fetch_source_work_dossier(source_work),
                    timeout=14.0,
                )
            except Exception:
                source_work_context = ""
        try:
            return await regenerate_characters_and_opening(
                logic_llm,
                source_work=source_work,
                source_work_context=source_work_context,
                title=body.title,
                world_setting=body.world_setting,
                protagonist_profile=body.protagonist_profile,
                protagonist_orientation=body.protagonist_orientation,
                auto_generate_characters=body.auto_generate_characters,
                manual_characters=body.manual_characters,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Не удалось обновить персонажей и первую сцену: {exc}",
            ) from exc

    @router.post("/api/chats/{chat_id}/graph-narrative")
    async def generate_graph_change_narrative(
        chat_id: str,
        body: GraphNarrativeRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        chat = db.get_chat(chat_id, user["id"])
        if not chat:
            raise HTTPException(status_code=404, detail="Чат не найден")
        changes = [c.strip() for c in body.changes if c and c.strip()]
        if not changes:
            return {"narrative": "", "message": None}
        characters = db.list_characters(chat_id)
        world_graph = db.get_world_graph(chat_id)
        clock = db.get_story_clock(chat_id)
        recent_msgs = db.get_messages(chat_id)[-6:]
        try:
            narrative = await narrate_graph_changes(
                logic_llm,
                chat=chat,
                graph_type=body.graph_type,
                changes=changes,
                characters=characters,
                locations=world_graph.get("locations") or [],
                clock=clock,
                recent_messages=recent_msgs,
            )
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Не удалось описать изменения в мире: {exc}",
            ) from exc

        if not narrative:
            return {"narrative": "", "message": None}

        saved_msg = db.add_message(chat_id, "assistant", narrative, message_type="normal")
        short_ep = narrative[:360].strip()
        if len(narrative) > 360:
            short_ep = short_ep.rsplit(" ", 1)[0] + "…"
        db.add_story_episode(
            chat_id,
            summary=short_ep,
            day_number=int((clock or {}).get("day_number") or 1),
            location_name="",
            participants=[c["name"] for c in characters[:6] if c.get("name")],
            tags=["изменение_мира", body.graph_type],
        )
        return {"narrative": narrative, "message": saved_msg}


    @router.post("/api/chats/{chat_id}/graph-generate")
    async def generate_graph_entity_endpoint(
        chat_id: str,
        body: GraphGenerateRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        chat = db.get_chat(chat_id, user["id"])
        if not chat:
            raise HTTPException(status_code=404, detail="Чат не найден")
        etype = "location" if body.entity_type == "location" else "character"
        characters = db.list_characters(chat_id)
        world_graph = db.get_world_graph(chat_id)
        clock = db.get_story_clock(chat_id)
        recent_msgs = db.get_messages(chat_id)[-6:]
        try:
            result = await generate_graph_entity(
                logic_llm,
                chat=chat,
                entity_type=etype,
                user_prompt=body.prompt,
                characters=characters,
                locations=world_graph.get("locations") or [],
                character_edges=world_graph.get("character_edges") or [],
                location_edges=world_graph.get("location_edges") or [],
                clock=clock,
                recent_messages=recent_msgs,
            )
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Не удалось сгенерировать элемент графа: {exc}",
            ) from exc
        return result

    @router.post("/api/chats/{chat_id}/summarize")
    async def summarize_chat_story(
        chat_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        chat = db.get_chat(chat_id, user["id"])
        if not chat:
            raise HTTPException(status_code=404, detail="Чат не найден")
        msgs = db.get_messages(chat_id)
        if not msgs:
            return {"story_summary": chat["story_summary"]}
        new_summary = await summarize_story_chunk(logic_llm, chat["story_summary"], msgs[-20:])
        db.update_chat(
            chat_id,
            user["id"],
            story_summary=new_summary,
            summarized_until_msg_id=msgs[-1]["id"],
        )
        return {"story_summary": new_summary}

    # ---------- Send / Regenerate / Continue Message ----------

    @router.post("/api/chats/{chat_id}/messages")
    async def send_message(
        chat_id: str,
        body: SendMessageRequest,
        request: Request,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> StreamingResponse:
        chat = db.get_chat(chat_id, user["id"])
        if not chat:
            raise HTTPException(status_code=404, detail="Чат не найден")

        if image_gen_mgr is not None and image_gen_mgr.has_pending_jobs(chat_id):
            cnt = image_gen_mgr.pending_jobs_count(chat_id)
            raise HTTPException(
                status_code=409,
                detail=(
                    f"В этом чате ещё идёт генерация изображений ({cnt}). Дождитесь завершения перед отправкой нового сообщения."
                    if cnt > 1
                    else "В этом чате ещё идёт генерация изображения. Дождитесь завершения перед отправкой нового сообщения."
                ),
            )

        raw_attachments = list(body.attachments or []) if not chat["story_mode"] else []
        if not body.regenerate and not body.continue_scene and not body.content.strip() and not raw_attachments:
            raise HTTPException(status_code=422, detail="Сообщение не может быть пустым")

        _bind_user_gemini_context(user["id"])
        api_llm_active_now = (not chat["story_mode"]) and gemini_cli_mgr.is_active()

        TEXT_EXTS = {
            ".txt", ".md", ".csv", ".json", ".xml", ".html", ".htm", ".css",
            ".js", ".ts", ".tsx", ".jsx", ".py", ".yaml", ".yml", ".toml",
            ".ini", ".cfg", ".conf", ".log", ".sql", ".sh", ".ps1", ".bat",
            ".java", ".c", ".cpp", ".h", ".hpp", ".cs", ".go", ".rs", ".php", ".rb",
        }
        API_BIN_MIMES = {
            "image/png", "image/jpeg", "image/webp", "image/gif",
            "application/pdf",
            "audio/mpeg", "audio/mp3", "audio/wav", "audio/ogg", "audio/mp4", "audio/x-m4a", "audio/webm",
            "video/mp4", "video/webm",
        }
        IMG_EXT_BY_MIME = {
            "image/png": ".png",
            "image/jpeg": ".jpg",
            "image/webp": ".webp",
            "image/gif": ".gif",
        }

        llm_binary_attachments: list[dict[str, str]] = []
        llm_text_blocks: list[str] = []
        attached_file_badges: list[str] = []
        saved_user_image_urls: list[str] = []

        if raw_attachments and not body.regenerate and not body.continue_scene:
            safe_chat_att = re.sub(r"[^a-zA-Z0-9_-]", "", str(chat_id)) or "chat"
            ts_att = int(time.time())
            for att_idx, att in enumerate(raw_attachments[:6], start=1):
                fname = Path(str(att.filename or f"file_{att_idx}.txt")).name
                fext = Path(fname).suffix.lower()
                mime = str(att.mime_type or "").strip().lower()
                b64_raw = str(att.data_base64 or "").strip()
                if b64_raw.startswith("data:") and "," in b64_raw:
                    hdr, b64_raw = b64_raw.split(",", 1)
                    m_hdr = re.match(r"data:([^;]+);base64", hdr, flags=re.IGNORECASE)
                    if m_hdr and not mime:
                        mime = m_hdr.group(1).lower()

                is_text_file = (
                    bool((att.text_content or "").strip())
                    or fext in TEXT_EXTS
                    or mime.startswith("text/")
                    or mime in {"application/json", "application/xml", "application/javascript"}
                )

                if is_text_file:
                    decoded_text = (att.text_content or "").strip()
                    if not decoded_text and b64_raw:
                        try:
                            raw_bytes = base64.b64decode(b64_raw, validate=False)
                        except Exception:
                            raise HTTPException(status_code=400, detail=f"Не удалось прочитать файл «{fname}».")
                        if len(raw_bytes) > 2 * 1024 * 1024:
                            raise HTTPException(status_code=400, detail=f"Текстовый файл «{fname}» превышает 2 МБ.")
                        try:
                            decoded_text = raw_bytes.decode("utf-8")
                        except UnicodeDecodeError:
                            decoded_text = raw_bytes.decode("cp1251", errors="replace")
                    if len(decoded_text) > 40000:
                        decoded_text = decoded_text[:40000] + "\n… [файл обрезан по лимиту длины]"
                    llm_text_blocks.append(f"[Прикреплённый файл: {fname}]\n```\n{decoded_text}\n```")
                    attached_file_badges.append(fname)
                else:
                    if not api_llm_active_now:
                        raise HTTPException(
                            status_code=400,
                            detail="Локальная LLM поддерживает только текстовые файлы. Для изображений, PDF и медиа переключитесь на LLM по API или режим создания изображений.",
                        )
                    if mime not in API_BIN_MIMES:
                        raise HTTPException(
                            status_code=400,
                            detail=f"Формат файла «{fname}» ({mime or 'неизвестный'}) не поддерживается моделью по API.",
                        )
                    if not b64_raw:
                        continue
                    try:
                        raw_bytes = base64.b64decode(b64_raw, validate=False)
                    except Exception:
                        raise HTTPException(status_code=400, detail=f"Не удалось декодировать файл «{fname}».")
                    if len(raw_bytes) > 15 * 1024 * 1024:
                        raise HTTPException(status_code=400, detail=f"Файл «{fname}» слишком большой (максимум 15 МБ).")
                    llm_binary_attachments.append({
                        "filename": fname,
                        "mime_type": mime,
                        "data_base64": b64_raw,
                    })
                    attached_file_badges.append(fname)
                    if mime in IMG_EXT_BY_MIME and image_gen_mgr is not None:
                        att_ext = IMG_EXT_BY_MIME[mime]
                        if att_ext in {".png", ".jpg", ".webp"}:
                            att_dir = image_gen_mgr.images_root / safe_chat_att
                            att_name = f"att_{ts_att}_{att_idx}{att_ext}"
                            write_encrypted_file(att_dir / att_name, raw_bytes)
                            saved_user_image_urls.append(f"/api/chats/{chat_id}/images/{att_name}")

        api_active = gemini_cli_mgr.is_active()
        story_engine_mode = (chat.get("story_engine_mode") or "local_director") if chat["story_mode"] else "auto"
        use_gemini_for_regular_chat = (not chat["story_mode"]) and api_active
        use_api_for_story_prose = bool(chat["story_mode"] and story_engine_mode == "auto" and api_active)
        use_api_director_first = bool(chat["story_mode"] and story_engine_mode == "local_director" and api_active)
        acquired = False
        waiter = None
        if not use_gemini_for_regular_chat and not use_api_for_story_prose and not use_api_director_first:
            try:
                acquired, waiter = gen_queue.enqueue(label="ответом локальной модели")
            except QueueFullError as exc:
                raise HTTPException(status_code=429, detail=str(exc)) from exc

        existing_messages = db.get_messages(chat_id)
        user_msg: dict[str, Any] | None = None
        updated_title = chat["title"]
        effective_user_text = body.content.strip()

        effective_msg_type = (
            body.message_type
            if chat["story_mode"] and body.message_type in {"action", "speech", "director"}
            else "normal"
        )

        if body.regenerate:
            # Удаляем последний ответ модели, если он есть, и генерируем заново
            if existing_messages and existing_messages[-1]["role"] == "assistant":
                db.delete_messages_from(chat_id, existing_messages[-1]["id"])
                existing_messages = existing_messages[:-1]
            last_user = next(
                (m for m in reversed(existing_messages) if m["role"] == "user"),
                None,
            )
            if last_user:
                effective_user_text = (
                    format_story_user_message(last_user["content"], last_user.get("message_type", "normal"))
                    if chat["story_mode"]
                    else last_user["content"]
                )
            else:
                effective_user_text = "(продолжение сцены)"
        elif body.continue_scene:
            effective_user_text = (
                "Главная героиня сейчас медлит и ничего не делает (бездействует/молчит). "
                "Продолжи текущую сцену налету и логично: покажи, как присутствующие прямо сейчас в сцене персонажи "
                "реагируют на её паузу в соответствии со своими характерами, отношениями к ГГ и друг с другом, "
                "сохраняя героиню в центре событий и не принимая решений за неё."
            )
        else:
            stored_user_text = effective_user_text
            if not stored_user_text and attached_file_badges:
                stored_user_text = "Проанализируй прикреплённые файлы."
            non_img_badges = [b for b in attached_file_badges if not any(b.lower().endswith(e) for e in (".png", ".jpg", ".jpeg", ".webp"))]
            if non_img_badges:
                badge_line = "Файлы: " + ", ".join(f"`{b}`" for b in non_img_badges)
                stored_user_text = f"{badge_line}\n\n{stored_user_text}" if stored_user_text else badge_line
            user_msg = db.add_message(
                chat_id,
                "user",
                stored_user_text,
                message_type=effective_msg_type,
            )
            if saved_user_image_urls:
                joined_att_urls = "|".join(saved_user_image_urls)
                db.update_message_image(chat_id, int(user_msg["id"]), joined_att_urls, "")
                user_msg["image_url"] = joined_att_urls
            if not existing_messages and chat["title"] in {"Новый чат", "Новая история"}:
                title_seed = effective_user_text or (", ".join(attached_file_badges[:2]) if attached_file_badges else "Новый чат")
                updated_title = auto_title(title_seed)
                db.update_chat(chat_id, user["id"], title=updated_title)

        characters = db.list_characters(chat_id) if chat["story_mode"] else []
        protag_name_for_turn = ""
        world_graph: dict[str, Any] | None = None
        relevant_eps: list[dict[str, Any]] | None = None

        # Формируем системный промпт (глобальный сверху + индивидуальный чата/истории)
        today_str = datetime.now().strftime("%Y-%m-%d")
        global_prompt = db.get_user_global_system_prompt(user["id"]).strip()
        if chat["story_mode"]:
            world_graph = db.get_world_graph(chat_id)
            protag_for_rag = next((c for c in characters if c.get("tag") == "protagonist"), None)
            protag_name_for_turn = (protag_for_rag.get("name") or "").strip() if protag_for_rag else ""
            protag_loc_rag = (protag_for_rag.get("location_name") or "").strip() if protag_for_rag else ""
            active_part_names = [
                c["name"]
                for c in characters
                if c.get("is_alive", True)
                and (
                    not protag_loc_rag
                    or (c.get("location_name") or "").strip().casefold() == protag_loc_rag.casefold()
                )
            ]
            relevant_eps = db.get_relevant_episodes(
                chat_id,
                participant_names=active_part_names,
                location_name=protag_loc_rag,
                limit=4,
            )
            chat_system = build_story_system_prompt(
                chat,
                characters,
                world_graph=world_graph,
                relevant_episodes=relevant_eps,
            )
            # В режиме истории держим компактное окно до 12 последних сообщений, чтобы не перегружать 8K контекст локальной модели
            context_messages = existing_messages[-min(RECENT_STORY_WINDOW, 12):]
            if body.regenerate and existing_messages:
                last_u = next((m for m in reversed(existing_messages) if m["role"] == "user"), None)
                if last_u:
                    effective_user_text = format_story_user_message(
                        last_u["content"],
                        last_u.get("message_type", "normal"),
                        protag_name=protag_name_for_turn,
                    )
        else:
            chat_system = chat["system_prompt"].strip()
            context_messages = existing_messages

        if global_prompt and chat_system:
            system_content = f"{global_prompt}\n\n{chat_system}"
        else:
            system_content = global_prompt or chat_system

        effective_web_search = "off" if chat.get("story_mode") else body.web_search
        if effective_web_search in {"auto", "always"}:
            system_content = f"{system_content}\nСегодняшняя дата: {today_str}.".strip()

        history: list[dict[str, Any]] = []
        if system_content:
            history.append({"role": "system", "content": system_content})
        for m in context_messages:
            msg_content = (
                format_story_user_message(
                    m["content"],
                    m.get("message_type", "normal"),
                    protag_name=protag_name_for_turn,
                )
                if chat["story_mode"] and m["role"] == "user"
                else m["content"]
            )
            history.append({"role": m["role"], "content": msg_content})

        if user_msg is not None:
            formatted_new_user = (
                format_story_user_message(
                    user_msg["content"],
                    user_msg.get("message_type", "normal"),
                    protag_name=protag_name_for_turn,
                )
                if chat["story_mode"]
                else (effective_user_text or "Проанализируй прикреплённые файлы.")
            )
            if llm_text_blocks and not chat["story_mode"]:
                formatted_new_user = formatted_new_user + "\n\n" + "\n\n".join(llm_text_blocks)
            new_hist_entry: dict[str, Any] = {"role": "user", "content": formatted_new_user}
            if llm_binary_attachments and not chat["story_mode"]:
                new_hist_entry["attachments"] = llm_binary_attachments
            history.append(new_hist_entry)
            if chat["story_mode"]:
                effective_user_text = formatted_new_user
        elif body.continue_scene:
            history.append({"role": "user", "content": effective_user_text})

        chat_temp = chat.get("temperature")
        chat_max_tok = chat.get("max_tokens")
        temperature = (
            body.temperature
            if body.temperature is not None
            else (chat_temp if chat_temp is not None else cfg.default_temperature)
        )
        max_tokens = (
            body.max_tokens
            if body.max_tokens is not None
            else (chat_max_tok if chat_max_tok is not None else cfg.default_max_tokens)
        )
        effective_enable_thinking = False if chat["story_mode"] else body.enable_thinking
        if chat["story_mode"] and chat_max_tok is None:
            story_cap = STORY_TURN_MAX_TOKENS.get(chat.get("turn_frequency") or "auto", 520)
            max_tokens = min(max_tokens, story_cap)
        top_p = body.top_p if body.top_p is not None else cfg.default_top_p

        async def _run_search(query: str) -> list[dict[str, str]]:
            return await asyncio.to_thread(
                search_web,
                query,
                max_results=cfg.web_search_max_results,
                proxy=cfg.search_proxy,
                tavily_api_key=cfg.tavily_api_key,
            )

        async def event_stream():
            _bind_user_gemini_context(user["id"])
            slot_held = acquired
            active_waiter = waiter
            waited_in_queue = False
            cancel_event = asyncio.Event()
            collected: list[str] = []
            leak_stopped = False

            def _release_gpu_slot() -> None:
                nonlocal slot_held, active_waiter
                if slot_held:
                    slot_held = False
                    gen_queue.release()
                elif active_waiter is not None:
                    gen_queue.cancel_waiter(active_waiter)
                    active_waiter = None

            async def _wait_for_gpu_slot():
                nonlocal slot_held, active_waiter, waited_in_queue
                if slot_held or active_waiter is None:
                    return
                waited_in_queue = True
                q_started = time.monotonic()
                last_emit_ts = 0.0
                last_pos = -1
                last_task = ""
                while not active_waiter.future.done():
                    if await request.is_disconnected():
                        gen_queue.cancel_waiter(active_waiter)
                        active_waiter = None
                        return
                    pos = gen_queue.position_of(active_waiter)
                    st = gen_queue.stats()
                    cur_task = str(st.get("active_task") or "")
                    now_m = time.monotonic()
                    if pos > 0 and (pos != last_pos or cur_task != last_task or (now_m - last_emit_ts) >= 1.0):
                        last_pos = pos
                        last_task = cur_task
                        last_emit_ts = now_m
                        yield f"data: {json.dumps({'type': 'queue', 'position': pos, 'total_queued': st.get('queued', pos), 'active_task': cur_task, 'elapsed_sec': int(now_m - q_started), 'stats': st}, ensure_ascii=False)}\n\n"
                    try:
                        await asyncio.wait_for(asyncio.shield(active_waiter.future), timeout=0.4)
                    except asyncio.TimeoutError:
                        continue
                slot_held = True
                active_waiter = None

            try:
                yield f"data: {json.dumps({'type': 'meta', 'user_message': user_msg, 'chat_title': updated_title}, ensure_ascii=False)}\n\n"

                if not slot_held and active_waiter is not None:
                    async for q_chunk in _wait_for_gpu_slot():
                        yield q_chunk
                    if not slot_held:
                        return

                direct_answer: str | None = None
                search_query: str | None = None
                # Автоматический ответ локального web-search уже готов до основного
                # стрима, поэтому его маршрут тоже должен считаться локальным.
                need_local_stream = True

                if effective_web_search == "always":
                    search_query = effective_user_text
                elif effective_web_search == "auto" and not use_gemini_for_regular_chat:
                    yield f"data: {json.dumps({'type': 'status', 'text': 'Проверяю, нужен ли поиск в сети…'}, ensure_ascii=False)}\n\n"
                    decision = await llm.decide_web_search(
                        history,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        top_p=top_p,
                        enable_thinking=body.enable_thinking,
                    )
                    if decision["action"] == "search":
                        search_query = decision["query"]
                    elif decision["action"] == "answer":
                        parts: list[str] = []
                        if decision.get("reasoning"):
                            parts.append(f"<think>\n{decision['reasoning']}\n</think>\n\n")
                        if decision.get("content"):
                            parts.append(decision["content"])
                        direct_answer = "".join(parts)

                if search_query:
                    yield f"data: {json.dumps({'type': 'status', 'text': f'🌐 Ищу в интернете: «{search_query}»…'}, ensure_ascii=False)}\n\n"
                    try:
                        results = await _run_search(search_query)
                        if results:
                            yield f"data: {json.dumps({'type': 'sources', 'sources': results}, ensure_ascii=False)}\n\n"
                        context_block = format_search_context(search_query, results)
                        prev_atts = history[-1].get("attachments") if history else None
                        history[-1] = {
                            "role": "user",
                            "content": f"{context_block}\n\nВопрос пользователя:\n{history[-1]['content']}",
                        }
                        if prev_atts:
                            history[-1]["attachments"] = prev_atts
                    except Exception as search_exc:
                        yield f"data: {json.dumps({'type': 'status', 'text': f'⚠️ Поиск не удался ({search_exc}), отвечаю без сети…'}, ensure_ascii=False)}\n\n"

                yield f"data: {json.dumps({'type': 'generating', 'after_queue': waited_in_queue}, ensure_ascii=False)}\n\n"

                if chat["story_mode"]:
                    if story_engine_mode == "local_director" and api_active:
                        route_text = "Гибридный режим: Gemini планирует сцену, локальная модель пишет текст…"
                        route_engine = "hybrid"
                    elif story_engine_mode == "auto" and api_active:
                        route_text = "Gemini пишет сцену; при отказе или 18+ контексте включится локальная модель…"
                        route_engine = "gemini"
                    else:
                        route_text = "Сцену пишет локальная модель на вашем ПК…"
                        route_engine = "local"
                    yield f"data: {json.dumps({'type': 'routing', 'engine': route_engine, 'mode': story_engine_mode, 'text': route_text}, ensure_ascii=False)}\n\n"
                    yield f"data: {json.dumps({'type': 'status', 'text': route_text}, ensure_ascii=False)}\n\n"

                if direct_answer is not None:
                    collected.append(direct_answer)
                    yield f"data: {json.dumps({'type': 'token', 'content': direct_answer}, ensure_ascii=False)}\n\n"
                else:
                    need_local_stream = True
                    skip_api_director = story_engine_mode == "local_only"
                    if use_gemini_for_regular_chat:
                        gemini_emitted = False
                        try:
                            async for token in gemini_cli_mgr.stream_messages(
                                history,
                                temperature=temperature,
                                max_tokens=max_tokens,
                                top_p=top_p,
                                cancel_event=cancel_event,
                            ):
                                if await request.is_disconnected():
                                    cancel_event.set()
                                    break
                                gemini_emitted = True
                                collected.append(token)
                                yield f"data: {json.dumps({'type': 'token', 'content': token}, ensure_ascii=False)}\n\n"
                            if gemini_emitted or cancel_event.is_set():
                                gemini_cli_mgr.success_count += 1
                                gemini_cli_mgr.last_error = ""
                                gemini_cli_mgr.runtime_engine = "gemini"
                                need_local_stream = False
                        except Exception as g_exc:
                            if gemini_emitted:
                                need_local_stream = False
                            else:
                                gemini_cli_mgr.fallback_count += 1
                                gemini_cli_mgr.runtime_engine = "local"
                                gemini_cli_mgr.last_error = f"Временный откат на локальную модель: {str(g_exc)[:180]}"
                                yield f"data: {json.dumps({'type': 'status', 'text': 'Gemini API временно недоступен — отвечаю локальной моделью…'}, ensure_ascii=False)}\n\n"
                    elif use_api_for_story_prose:
                        proactive_local = should_route_story_to_local(
                            effective_user_text,
                            chat.get("current_scene") or "",
                            context_messages[-2:],
                        )
                        if proactive_local:
                            skip_api_director = True
                            yield f"data: {json.dumps({'type': 'status', 'text': 'Сцена передана локальной модели…'}, ensure_ascii=False)}\n\n"
                        else:
                            story_api_flushed = False
                            api_refused_scene = False
                            pending_buf: list[str] = []
                            pending_len = 0
                            try:
                                async for token in gemini_cli_mgr.stream_messages(
                                    history,
                                    temperature=temperature,
                                    max_tokens=max_tokens,
                                    top_p=top_p,
                                    cancel_event=cancel_event,
                                ):
                                    if await request.is_disconnected():
                                        cancel_event.set()
                                        break
                                    if not story_api_flushed:
                                        pending_buf.append(token)
                                        pending_len += len(token)
                                        buf_text = "".join(pending_buf)
                                        if looks_like_api_refusal(buf_text):
                                            api_refused_scene = True
                                            cancel_event.set()
                                            pending_buf.clear()
                                            break
                                        if pending_len >= 160:
                                            story_api_flushed = True
                                            collected.append(buf_text)
                                            pending_buf.clear()
                                            if has_story_meta_leak(buf_text):
                                                leak_stopped = True
                                                cancel_event.set()
                                                break
                                            yield f"data: {json.dumps({'type': 'token', 'content': buf_text}, ensure_ascii=False)}\n\n"
                                    else:
                                        collected.append(token)
                                        if has_story_meta_leak("".join(collected)):
                                            leak_stopped = True
                                            cancel_event.set()
                                            break
                                        yield f"data: {json.dumps({'type': 'token', 'content': token}, ensure_ascii=False)}\n\n"

                                if api_refused_scene:
                                    cancel_event = asyncio.Event()
                                    skip_api_director = True
                                    need_local_stream = True
                                    yield f"data: {json.dumps({'type': 'status', 'text': 'Переключаюсь на локальную модель для этой сцены…'}, ensure_ascii=False)}\n\n"
                                elif pending_buf:
                                    buf_text = "".join(pending_buf)
                                    pending_buf.clear()
                                    if looks_like_api_refusal(buf_text):
                                        cancel_event = asyncio.Event()
                                        skip_api_director = True
                                        need_local_stream = True
                                        yield f"data: {json.dumps({'type': 'status', 'text': 'Переключаюсь на локальную модель для этой сцены…'}, ensure_ascii=False)}\n\n"
                                    else:
                                        story_api_flushed = True
                                        collected.append(buf_text)
                                        yield f"data: {json.dumps({'type': 'token', 'content': buf_text}, ensure_ascii=False)}\n\n"
                                        gemini_cli_mgr.success_count += 1
                                        gemini_cli_mgr.last_error = ""
                                        gemini_cli_mgr.runtime_engine = "gemini"
                                        need_local_stream = False
                                elif story_api_flushed or cancel_event.is_set():
                                    gemini_cli_mgr.success_count += 1
                                    gemini_cli_mgr.last_error = ""
                                    gemini_cli_mgr.runtime_engine = "gemini"
                                    need_local_stream = False
                                else:
                                    skip_api_director = True
                                    need_local_stream = True
                            except Exception as g_exc:
                                if story_api_flushed:
                                    need_local_stream = False
                                else:
                                    pending_buf.clear()
                                    gemini_cli_mgr.fallback_count += 1
                                    gemini_cli_mgr.runtime_engine = "local"
                                    gemini_cli_mgr.last_error = f"Временный откат на локальную модель: {str(g_exc)[:180]}"
                                    skip_api_director = True
                                    need_local_stream = True
                                    yield f"data: {json.dumps({'type': 'status', 'text': 'Облачный API временно недоступен — продолжаю сцену локальной моделью…'}, ensure_ascii=False)}\n\n"

                    if need_local_stream:
                        if chat["story_mode"] and api_active and story_engine_mode == "local_director" and not skip_api_director:
                            yield f"data: {json.dumps({'type': 'status', 'text': 'Режиссёр (API) сверяет граф мира и планирует сцену…'}, ensure_ascii=False)}\n\n"
                            director_brief = ""
                            try:
                                director_brief = await asyncio.wait_for(
                                    plan_story_turn(
                                        gemini_cli_mgr,
                                        chat,
                                        characters,
                                        context_messages,
                                        effective_user_text,
                                        world_graph=world_graph,
                                        is_continue=bool(body.continue_scene),
                                    ),
                                    timeout=10.0,
                                )
                            except Exception:
                                director_brief = ""
                            if director_brief:
                                upgraded_story_sys = build_story_system_prompt(
                                    chat,
                                    characters,
                                    world_graph=world_graph,
                                    relevant_episodes=relevant_eps,
                                    director_brief=director_brief,
                                )
                                upgraded_sys = f"{global_prompt}\n\n{upgraded_story_sys}" if global_prompt else upgraded_story_sys
                                if history and history[0].get("role") == "system":
                                    history[0] = {"role": "system", "content": upgraded_sys}
                                else:
                                    history.insert(0, {"role": "system", "content": upgraded_sys})
                            yield f"data: {json.dumps({'type': 'generating', 'after_queue': waited_in_queue}, ensure_ascii=False)}\n\n"

                        if not slot_held:
                            try:
                                fb_acq, fb_waiter = gen_queue.enqueue(label="ответом локальной модели")
                            except QueueFullError as q_exc:
                                raise RuntimeError(str(q_exc)) from q_exc
                            if fb_acq:
                                slot_held = True
                            else:
                                active_waiter = fb_waiter
                                async for q_chunk in _wait_for_gpu_slot():
                                    yield q_chunk
                                if not slot_held:
                                    return
                                yield f"data: {json.dumps({'type': 'generating', 'after_queue': True}, ensure_ascii=False)}\n\n"
                        local_history = [{"role": m["role"], "content": m["content"]} for m in history]
                        async for token in llm.stream_generate(
                            local_history,
                            temperature=temperature,
                            max_tokens=max_tokens,
                            top_p=top_p,
                            enable_thinking=effective_enable_thinking,
                            cancel_event=cancel_event,
                        ):
                            if await request.is_disconnected():
                                cancel_event.set()
                                break
                            collected.append(token)
                            if chat["story_mode"] and has_story_meta_leak("".join(collected)):
                                leak_stopped = True
                                cancel_event.set()
                                break
                            yield f"data: {json.dumps({'type': 'token', 'content': token}, ensure_ascii=False)}\n\n"

                # Освобождаем GPU-слот сразу после завершения стриминга текста,
                # чтобы облачный пост-анализ мира (WorldStateWorker) не держал видеокарту.
                _release_gpu_slot()

                full_reply = "".join(collected).strip()
                if chat["story_mode"] and full_reply:
                    full_reply = sanitize_story_output(full_reply)
                    prev_asst_text = next(
                        (m["content"] for m in reversed(context_messages) if m.get("role") == "assistant" and m.get("content")),
                        "",
                    )
                    if prev_asst_text:
                        full_reply = strip_echoed_prefix(full_reply, prev_asst_text)
                responding_model = ""
                try:
                    if not need_local_stream:
                        st_api = gemini_cli_mgr.get_status()
                        responding_model = str(st_api.get("last_used_short") or st_api.get("effective_short") or st_api.get("model_short") or "").strip()
                    else:
                        st_llama = await llama_mgr.get_status() if llama_mgr else {}
                        raw_local = str(
                            st_llama.get("active_model_name")
                            or st_llama.get("model_name")
                            or st_llama.get("active_model")
                            or cfg.model_name
                            or "Локальная модель"
                        ).strip()
                        responding_model = raw_local[:-5] if raw_local.lower().endswith(".gguf") else raw_local
                except Exception:
                    responding_model = ""
                if responding_model:
                    yield f"data: {json.dumps({'type': 'model_used', 'model_name': responding_model, 'engine': 'local' if need_local_stream else 'gemini'}, ensure_ascii=False)}\n\n"

                assistant_msg = None
                if full_reply:
                    assistant_msg = db.add_message(chat_id, "assistant", full_reply, model_name=responding_model)

                # Лёгкий программный пост-валидатор ответа (без вызова LLM)
                if chat["story_mode"] and full_reply and (not cancel_event.is_set() or leak_stopped):
                    val_warnings = validate_story_response(full_reply, characters)
                    if val_warnings:
                        yield f"data: {json.dumps({'type': 'story_validation', 'warnings': val_warnings}, ensure_ascii=False)}\n\n"

                # В режиме истории обновляем карточки персонажей, шкалу отношений, канон мира/ГГ и хронику
                if (
                    chat["story_mode"]
                    and chat.get("story_tracker", True)
                    and full_reply
                    and (not cancel_event.is_set() or leak_stopped)
                ):
                    try:
                        current_wg = db.get_world_graph(chat_id)
                        worker_res = await world_worker.run_turn_analysis(
                            chat_id=chat_id,
                            user_id=user["id"],
                            chat=chat,
                            characters=characters,
                            user_text=effective_user_text,
                            assistant_text=full_reply,
                            world_graph=current_wg,
                            timeout_sec=35.0,
                        )
                        turn_updates = worker_res.get("turn_updates") or {}
                        updated_chat_after_worker = (
                            worker_res.get("chat") or db.get_chat(chat_id, user["id"]) or chat
                        )

                        new_scene = updated_chat_after_worker.get("current_scene") or ""
                        new_world = updated_chat_after_worker.get("world_setting") or ""
                        new_protag = updated_chat_after_worker.get("protagonist_profile") or ""
                        new_summary = updated_chat_after_worker.get("story_summary") or ""
                        summarized_until_id = updated_chat_after_worker.get("summarized_until_msg_id", 0)

                        # Авто-сжатие хроники, если накопилось много новых сообщений
                        all_msgs = db.get_messages(chat_id)
                        unsummarized = [
                            m
                            for m in all_msgs[:-RECENT_STORY_WINDOW]
                            if m["id"] > summarized_until_id
                        ] if len(all_msgs) > RECENT_STORY_WINDOW else []

                        if len(unsummarized) >= AUTO_SUMMARIZE_THRESHOLD:
                            new_summary = await summarize_story_chunk(
                                logic_llm, new_summary, unsummarized
                            )
                            db.update_chat(
                                chat_id,
                                user["id"],
                                story_summary=new_summary,
                                summarized_until_msg_id=unsummarized[-1]["id"],
                            )

                        fresh_chars = db.list_characters(chat_id)
                        if assistant_msg and assistant_msg.get("id"):
                            clk_snap = db.get_story_clock(chat_id)
                            protag_snap = next((c for c in fresh_chars if c.get("tag") == "protagonist"), None)
                            snap_parts = [f"День {clk_snap.get('day_number', 1)}"]
                            if clk_snap.get("time_of_day"):
                                snap_parts.append(clk_snap["time_of_day"])
                            if protag_snap and (protag_snap.get("location_name") or "").strip():
                                snap_parts.append(protag_snap["location_name"].strip())
                            db.create_story_snapshot(
                                chat_id,
                                user["id"],
                                int(assistant_msg["id"]),
                                label=" · ".join(snap_parts),
                            )
                        fresh_wg = db.get_world_graph(chat_id)
                        story_payload = {
                            "type": "story_update",
                            "characters": fresh_chars,
                            "world_graph": fresh_wg,
                            "story_summary": new_summary,
                            "current_scene": new_scene,
                            "world_setting": new_world,
                            "protagonist_profile": new_protag,
                        }
                        yield f"data: {json.dumps(story_payload, ensure_ascii=False)}\n\n"

                        illus = turn_updates.get("illustration") if isinstance(turn_updates, dict) else None
                        if (
                            image_gen_mgr is not None
                            and image_gen_mgr.is_auto_enabled()
                            and bool(chat.get("auto_illustrate", True))
                            and isinstance(illus, dict)
                            and illus.get("should_generate")
                            and assistant_msg
                            and assistant_msg.get("id")
                        ):
                            _cd_turns = int(image_gen_mgr.get_settings().get("auto_turn_cooldown", 3))
                            _assist_msgs = [m for m in db.get_messages(chat_id) if m.get("role") == "assistant"]
                            _turns_since_img = 0
                            for _m in reversed(_assist_msgs[:-1]):
                                if (_m.get("image_url") or "").strip():
                                    break
                                _turns_since_img += 1
                            _has_prev_img = any((_m.get("image_url") or "").strip() for _m in _assist_msgs[:-1])
                            if (not _has_prev_img) or (_turns_since_img >= _cd_turns):
                                _msg_id_bg = int(assistant_msg["id"])
                                _style_bg = str(image_gen_mgr.get_settings().get("style_preset") or "cinematic_book")
                                _prompt_bg = build_story_image_prompt(
                                    chat=chat,
                                    characters=fresh_chars,
                                    world_graph=fresh_wg,
                                    assistant_text=full_reply,
                                    scene_focus=str(illus.get("scene_focus") or ""),
                                    style_preset=_style_bg,
                                )
                                _schedule_story_image(chat_id, _msg_id_bg, _prompt_bg, str(illus.get("reason") or ""))
                                yield f"data: {json.dumps({'type': 'image_pending', 'message_id': _msg_id_bg, 'reason': str(illus.get('reason') or '')}, ensure_ascii=False)}\n\n"
                    except Exception:
                        # Ошибка трекера не должна ломать уже сгенерированный ответ
                        pass

                yield f"data: {json.dumps({'type': 'done', 'assistant_message': assistant_msg, 'chat_title': updated_title}, ensure_ascii=False)}\n\n"
            except Exception as exc:
                yield f"data: {json.dumps({'type': 'error', 'detail': str(exc)}, ensure_ascii=False)}\n\n"
            finally:
                _release_gpu_slot()

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )


    def _schedule_story_image(chat_id: str, message_id: int, prompt: str, reason: str = "") -> None:
        if image_gen_mgr is None:
            return
        safe_chat = re.sub(r"[^a-zA-Z0-9_-]", "", str(chat_id)) or "chat"
        filename = f"msg_{message_id}_{int(time.time())}.png"
        dest_path = image_gen_mgr.images_root / safe_chat / filename
        public_url = f"/api/chats/{chat_id}/images/{filename}"
        image_gen_mgr.set_job(
            chat_id,
            message_id,
            {
                "status": "pending",
                "mode": "story",
                "reason": reason,
                "stage": "queued",
                "stage_label": "Подготовка очереди",
                "detail": "Задача поставлена в очередь рендера ComfyUI…",
                "progress": 4,
                "step": None,
                "total_steps": None,
                "gpu_temp": None,
                "image_url": "",
                "error": "",
            },
        )

        cancel_ev = image_gen_mgr.register_cancel_event(chat_id, message_id)

        async def _worker() -> None:
            try:
                await image_gen_mgr.generate_image(
                    prompt,
                    dest_path,
                    progress_cb=lambda p: image_gen_mgr.update_job(chat_id, message_id, p),
                    cancel_event=cancel_ev,
                    job_key=(str(chat_id), int(message_id)),
                )
                db.update_message_image(chat_id, message_id, public_url, prompt)
                image_gen_mgr.set_job(
                    chat_id,
                    message_id,
                    {
                        "status": "done",
                        "mode": "story",
                        "stage": "done",
                        "stage_label": "Готово",
                        "progress": 100,
                        "image_url": public_url,
                        "image_prompt": prompt,
                        "error": "",
                    },
                )
            except Exception as exc:
                err_text = str(exc).strip() or "Не удалось сгенерировать иллюстрацию."
                image_gen_mgr.set_job(
                    chat_id,
                    message_id,
                    {
                        "status": "error",
                        "mode": "story",
                        "stage": "error",
                        "stage_label": "Генерация прервана",
                        "image_url": "",
                        "error": err_text,
                    },
                )
            finally:
                image_gen_mgr.clear_cancel_event(chat_id, message_id)

        asyncio.create_task(_worker())

    @router.post("/api/chats/{chat_id}/messages/{message_id}/illustrate")
    async def illustrate_story_message(
        chat_id: str,
        message_id: int,
        body: IllustrateMessageRequest | None = None,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if image_gen_mgr is None:
            raise HTTPException(status_code=503, detail="Модуль генерации изображений недоступен.")
        if not image_gen_mgr.enabled:
            raise HTTPException(
                status_code=400,
                detail="Генерация изображений выключена. Включите её в Настройки → Модели → Локальная генерация изображений (ComfyUI).",
            )
        chat = db.get_chat(chat_id, user["id"])
        if not chat:
            raise HTTPException(status_code=404, detail="Чат не найден.")
        msg = db.get_message_by_id(chat_id, message_id)
        if not msg:
            raise HTTPException(status_code=404, detail="Сообщение не найдено.")
        chars = db.list_characters(chat_id)
        wg = db.get_world_graph(chat_id)
        style_preset = str(image_gen_mgr.get_settings().get("style_preset") or "cinematic_book")
        custom = (body.custom_prompt if body else "").strip()
        prompt = build_story_image_prompt(
            chat=chat,
            characters=chars,
            world_graph=wg,
            assistant_text=str(msg.get("content") or ""),
            scene_focus=custom,
            style_preset=style_preset,
        )
        _schedule_story_image(chat_id, message_id, prompt, "manual")
        return {"status": "pending", "message_id": message_id}

    @router.get("/api/chats/{chat_id}/messages/{message_id}/image-status")
    async def get_story_message_image_status(
        chat_id: str,
        message_id: int,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        chat = db.get_chat(chat_id, user["id"])
        if not chat:
            raise HTTPException(status_code=404, detail="Чат не найден.")
        job = image_gen_mgr.get_job(chat_id, message_id) if image_gen_mgr else {"status": "idle"}
        active_cnt = image_gen_mgr.pending_jobs_count(chat_id) if image_gen_mgr else 0
        if job.get("status") in ("pending", "error"):
            return {**job, "active_count": active_cnt}
        msg = db.get_message_by_id(chat_id, message_id)
        if msg and (msg.get("image_url") or "").strip():
            return {
                "status": "done",
                "image_url": msg["image_url"],
                "image_prompt": msg.get("image_prompt", ""),
                "error": "",
                "active_count": active_cnt,
            }
        return {**job, "active_count": active_cnt}

    @router.post("/api/chats/{chat_id}/generate-image")
    async def generate_chat_image(
        chat_id: str,
        body: GenerateChatImageRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if image_gen_mgr is None:
            raise HTTPException(status_code=503, detail="Модуль генерации изображений недоступен.")
        chat = db.get_chat(chat_id, user["id"])
        if not chat:
            raise HTTPException(status_code=404, detail="Чат не найден.")
        if image_gen_mgr.has_pending_jobs(chat_id):
            raise HTTPException(
                status_code=409,
                detail="В этом чате уже идёт генерация изображения. Дождитесь её завершения.",
            )

        clean_prompt = (body.prompt or "").strip()
        uploaded_files = [f for f in (body.images or []) if (f.data_base64 or "").strip()]
        if not clean_prompt:
            if uploaded_files:
                raise HTTPException(
                    status_code=400,
                    detail="Опишите текстом, как изменить или стилизовать прикреплённое изображение.",
                )
            raise HTTPException(
                status_code=400,
                detail="Введите текстовый промпт для генерации изображения.",
            )

        cfg = image_gen_mgr.get_settings()
        if not (cfg.get("diffusion_model") and cfg.get("text_encoder") and cfg.get("vae_model")):
            raise HTTPException(
                status_code=400,
                detail="В настройках ComfyUI не выбраны файлы модели Qwen-Image 2.1 (Diffusion, Text Encoder и VAE).",
            )

        safe_chat = re.sub(r"[^a-zA-Z0-9_-]", "", str(chat_id)) or "chat"
        chat_img_dir = image_gen_mgr.images_root / safe_chat
        chat_img_dir.mkdir(parents=True, exist_ok=True)

        allowed_ext = {".png": ".png", ".jpg": ".jpg", ".jpeg": ".jpeg", ".webp": ".webp"}
        mime_to_ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}
        saved_ref_paths: list[Path] = []
        ref_urls: list[str] = []
        ts_now = int(time.time())

        for idx, up in enumerate(uploaded_files[:4], start=1):
            b64_str = up.data_base64.strip()
            mime_from_url = ""
            if b64_str.startswith("data:") and "," in b64_str:
                header, b64_str = b64_str.split(",", 1)
                m = re.match(r"data:([^;]+);base64", header, flags=re.IGNORECASE)
                if m:
                    mime_from_url = m.group(1).lower()
            try:
                raw = base64.b64decode(b64_str, validate=False)
            except Exception:
                raise HTTPException(status_code=400, detail="Не удалось декодировать прикреплённое изображение.")
            if not raw:
                continue
            if len(raw) > 15 * 1024 * 1024:
                raise HTTPException(
                    status_code=400,
                    detail=f"Файл «{up.filename}» слишком большой (максимум 15 МБ).",
                )
            orig_ext = Path(str(up.filename or "")).suffix.lower()
            ext = (
                allowed_ext.get(orig_ext)
                or mime_to_ext.get(mime_from_url)
                or mime_to_ext.get(str(up.mime_type or "").lower())
            )
            if not ext:
                raise HTTPException(
                    status_code=400,
                    detail="Поддерживаются только изображения PNG, JPEG и WebP.",
                )
            ref_name = f"ref_{ts_now}_{idx}{ext}"
            ref_path = chat_img_dir / ref_name
            write_encrypted_file(ref_path, raw)
            saved_ref_paths.append(ref_path)
            ref_urls.append(f"/api/chats/{chat_id}/images/{ref_name}")

        mode = "i2i" if saved_ref_paths else "t2i"
        user_msg = db.add_message(chat_id, "user", clean_prompt, message_type="normal")
        user_msg_id = int(user_msg["id"])
        joined_ref_urls = "|".join(ref_urls)
        if joined_ref_urls:
            db.update_message_image(chat_id, user_msg_id, joined_ref_urls, "")

        if (chat.get("title") or "").strip() in ("", "Новый чат"):
            new_title = clean_prompt[:48] + ("…" if len(clean_prompt) > 48 else "")
            try:
                db.rename_chat(chat_id, user["id"], new_title)
            except Exception:
                pass

        batch_count = max(1, min(8, int(getattr(body, "count", 1) or 1)))
        assistant_msg = db.add_message(chat_id, "assistant", "", message_type="normal")
        assistant_msg_id = int(assistant_msg["id"])

        image_gen_mgr.set_job(
            chat_id,
            assistant_msg_id,
            {
                "status": "pending",
                "mode": mode,
                "reason": mode,
                "batch_index": None,
                "batch_total": batch_count,
                "completed_urls": [],
                "failed_count": 0,
                "stage": "queued",
                "stage_label": "Подготовка очереди",
                "detail": (
                    f"Батч из {batch_count} изображений поставлен в очередь ComfyUI…"
                    if batch_count > 1
                    else "Задача поставлена в очередь рендера ComfyUI…"
                ),
                "progress": 4,
                "step": None,
                "total_steps": None,
                "gpu_temp": None,
                "image_url": "",
                "error": "",
            },
        )

        async def _batch_worker() -> None:
            dest_paths = [
                chat_img_dir / f"msg_{assistant_msg_id}_{ts_now}_{idx}.png"
                for idx in range(1, batch_count + 1)
            ]
            public_urls = [
                f"/api/chats/{chat_id}/images/msg_{assistant_msg_id}_{ts_now}_{idx}.png"
                for idx in range(1, batch_count + 1)
            ]

            def _on_progress(p: dict[str, Any]) -> None:
                image_gen_mgr.update_job(
                    chat_id,
                    assistant_msg_id,
                    {
                        **p,
                        "batch_index": None,
                        "batch_total": batch_count,
                        "completed_urls": [],
                        "failed_count": 0,
                    },
                )

            effective_prompt = clean_prompt
            style_id = str(getattr(body, "style_preset", "") or "").strip()
            if style_id:
                from ..services.image_gen import STYLE_PRESETS
                preset = STYLE_PRESETS.get(style_id)
                if preset and preset.get("prompt_suffix"):
                    effective_prompt = f"{clean_prompt}, {preset['prompt_suffix']}"

            cancel_ev = image_gen_mgr.register_cancel_event(chat_id, assistant_msg_id)
            try:
                res = await image_gen_mgr.generate_image(
                    effective_prompt,
                    dest_paths[0],
                    dest_paths=dest_paths,
                    allow_when_disabled=True,
                    ref_image_paths=saved_ref_paths or None,
                    width=body.width,
                    height=body.height,
                    steps=body.steps,
                    cfg=body.cfg,
                    denoise=body.denoise,
                    seed=body.seed,
                    negative_prompt=body.negative_prompt,
                    sampler_name=body.sampler_name,
                    progress_cb=_on_progress,
                    cancel_event=cancel_ev,
                    job_key=(str(chat_id), int(assistant_msg_id)),
                )
                saved_count = max(1, min(len(public_urls), int(res.get("count") or len(public_urls))))
                completed_urls = public_urls[:saved_count]
                joined_urls = "|".join(completed_urls)
                db.update_message_image(chat_id, assistant_msg_id, joined_urls, clean_prompt)
                image_gen_mgr.set_job(
                    chat_id,
                    assistant_msg_id,
                    {
                        "status": "done",
                        "mode": mode,
                        "reason": mode,
                        "batch_index": saved_count,
                        "batch_total": batch_count,
                        "completed_urls": completed_urls,
                        "failed_count": max(0, batch_count - saved_count),
                        "stage": "done",
                        "stage_label": "Готово",
                        "progress": 100,
                        "image_url": joined_urls,
                        "image_prompt": clean_prompt,
                        "error": "",
                    },
                )
            except Exception as exc:
                err_text = str(exc).strip() or "Не удалось сгенерировать изображение."
                try:
                    db.update_message(
                        chat_id,
                        assistant_msg_id,
                        f"**Генерация прервана:** {err_text}",
                    )
                except Exception:
                    pass
                image_gen_mgr.set_job(
                    chat_id,
                    assistant_msg_id,
                    {
                        "status": "error",
                        "mode": mode,
                        "reason": mode,
                        "batch_index": None,
                        "batch_total": batch_count,
                        "completed_urls": [],
                        "failed_count": batch_count,
                        "stage": "error",
                        "stage_label": "Генерация прервана",
                        "image_url": "",
                        "error": err_text,
                    },
                )
            finally:
                image_gen_mgr.clear_cancel_event(chat_id, assistant_msg_id)

        asyncio.create_task(_batch_worker())

        return {
            "status": "pending",
            "mode": mode,
            "count": batch_count,
            "user_message": {
                **user_msg,
                "image_url": joined_ref_urls,
            },
            "assistant_message": assistant_msg,
            "assistant_messages": [assistant_msg],
        }

    @router.post("/api/chats/{chat_id}/cancel-image-generation")
    async def cancel_chat_image_generation(
        chat_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if image_gen_mgr is None:
            raise HTTPException(status_code=503, detail="Модуль генерации изображений недоступен.")
        chat = db.get_chat(chat_id, user["id"])
        if not chat:
            raise HTTPException(status_code=404, detail="Чат не найден.")
        cancelled_ids = await image_gen_mgr.cancel_chat_jobs(chat_id)
        return {"status": "cancelling", "cancelled_ids": cancelled_ids}

    @router.get("/api/chats/{chat_id}/images/{filename}")
    async def serve_story_image(
        chat_id: str,
        filename: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> Response:
        if image_gen_mgr is None:
            raise HTTPException(status_code=404, detail="Изображение не найдено.")
        chat = db.get_chat(chat_id, user["id"])
        if not chat:
            raise HTTPException(status_code=404, detail="Чат не найден.")
        safe_name = Path(filename).name
        if not re.fullmatch(r"[a-zA-Z0-9_.-]+\.(png|jpe?g|webp)", safe_name, flags=re.IGNORECASE):
            raise HTTPException(status_code=400, detail="Некорректное имя файла.")
        safe_chat = re.sub(r"[^a-zA-Z0-9_-]", "", str(chat_id)) or "chat"
        target = (image_gen_mgr.images_root / safe_chat / safe_name).resolve()
        if not target.exists() or image_gen_mgr.images_root not in target.parents:
            raise HTTPException(status_code=404, detail="Изображение не найдено.")
        ext = target.suffix.lower()
        media = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}.get(ext, "image/png")
        try:
            raw = read_decrypted_file(target)
        except Exception:
            raise HTTPException(status_code=500, detail="Не удалось расшифровать изображение.")
        return Response(content=raw, media_type=media, headers={"Cache-Control": "private, max-age=3600"})

    # ---------- Локальная генерация видео (T2V / I2V, строго вручную) ----------

    def _decode_video_ref_data_url(raw_val: str) -> tuple[bytes, str] | None:
        s = (raw_val or "").strip()
        if not s:
            return None
        ext = ".png"
        b64_payload = s
        if s.startswith("data:"):
            parts = s.split(",", 1)
            if len(parts) != 2:
                return None
            header, b64_payload = parts
            low_h = header.lower()
            if "jpeg" in low_h or "jpg" in low_h:
                ext = ".jpg"
            elif "webp" in low_h:
                ext = ".webp"
            elif "png" not in low_h:
                raise HTTPException(status_code=400, detail="Поддерживаются только изображения PNG, JPG или WebP.")
        try:
            raw_bytes = base64.b64decode(b64_payload, validate=False)
        except Exception:
            raise HTTPException(status_code=400, detail="Некорректный формат референсного изображения.")
        if not raw_bytes or len(raw_bytes) > 12 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="Размер референсного изображения должен быть до 12 МБ.")
        return raw_bytes, ext

    def _collect_video_overrides(body: Any) -> dict[str, Any]:
        if body is None:
            return {}
        fields = (
            "model_family",
            "width",
            "height",
            "duration_sec",
            "fps",
            "steps",
            "cfg",
            "shift",
            "seed",
            "negative_prompt",
            "lora_name",
            "lora_strength",
        )
        return {k: getattr(body, k) for k in fields if getattr(body, k, None) is not None}

    def _spawn_video_job(
        *,
        chat_id: str,
        message_id: int,
        prompt: str,
        ref_image_path: Path | None,
        overrides: dict[str, Any],
        mode: str,
    ) -> None:
        safe_chat = re.sub(r"[^a-zA-Z0-9_-]", "", str(chat_id)) or "chat"
        vid_dir = video_gen_mgr.videos_root / safe_chat
        vid_dir.mkdir(parents=True, exist_ok=True)
        ts_now = int(time.time())
        filename = f"vid_{message_id}_{ts_now}.mp4"
        dest_path = vid_dir / filename
        public_url = f"/api/chats/{chat_id}/videos/{filename}"

        video_gen_mgr.set_job(
            chat_id,
            message_id,
            {
                "status": "pending",
                "mode": mode,
                "prompt": prompt,
                "stage": "queued",
                "stage_label": "Подготовка видео",
                "progress": 4,
                "detail": "Постановка задачи в очередь видеокарты…",
                "started_at": time.time(),
            },
        )
        cancel_ev = video_gen_mgr.register_cancel_event(chat_id, message_id)

        def _on_progress(p: dict[str, Any]) -> None:
            video_gen_mgr.update_job(
                chat_id,
                message_id,
                {
                    "stage": p.get("stage"),
                    "stage_label": p.get("stage_label"),
                    "progress": p.get("progress"),
                    "detail": p.get("detail"),
                    "step": p.get("step"),
                    "total_steps": p.get("total_steps"),
                    "gpu_temp": p.get("gpu_temp"),
                },
            )

        async def _worker() -> None:
            try:
                await video_gen_mgr.generate_video(
                    prompt,
                    dest_path,
                    ref_image_path=ref_image_path,
                    params=overrides,
                    progress_cb=_on_progress,
                    cancel_event=cancel_ev,
                    job_key=(chat_id, message_id),
                )
                db.update_message_video(chat_id, message_id, public_url, prompt)
                video_gen_mgr.set_job(
                    chat_id,
                    message_id,
                    {
                        "status": "done",
                        "mode": mode,
                        "video_url": public_url,
                        "video_prompt": prompt,
                        "progress": 100,
                    },
                )
            except Exception as exc:
                err_txt = str(exc)
                is_cancelled = cancel_ev.is_set() or "отменена" in err_txt.lower()
                video_gen_mgr.set_job(
                    chat_id,
                    message_id,
                    {
                        "status": "cancelled" if is_cancelled else "error",
                        "mode": mode,
                        "error": err_txt,
                    },
                )
            finally:
                video_gen_mgr.clear_cancel_event(chat_id, message_id)

        asyncio.create_task(_worker())

    @router.post("/api/chats/{chat_id}/generate-video")
    async def generate_chat_video(
        chat_id: str,
        body: GenerateChatVideoRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if video_gen_mgr is None:
            raise HTTPException(status_code=503, detail="Модуль генерации видео недоступен.")
        if not video_gen_mgr.enabled:
            raise HTTPException(
                status_code=400,
                detail="Генерация видео выключена. Включите её в Настройки → Модели → Локальная генерация видео (Wan).",
            )
        chat = db.get_chat(chat_id, user["id"])
        if not chat:
            raise HTTPException(status_code=404, detail="Чат не найден.")
        clean_prompt = (body.prompt or "").strip()
        if not clean_prompt:
            raise HTTPException(status_code=400, detail="Введите описание сцены для видео.")

        ref_path: Path | None = None
        ref_url = ""
        if body.images and image_gen_mgr is not None:
            decoded = _decode_video_ref_data_url(body.images[0])
            if decoded is not None:
                raw_bytes, ext = decoded
                safe_chat = re.sub(r"[^a-zA-Z0-9_-]", "", str(chat_id)) or "chat"
                ref_dir = image_gen_mgr.images_root / safe_chat
                ref_dir.mkdir(parents=True, exist_ok=True)
                ref_name = f"vidref_{int(time.time() * 1000)}{ext}"
                ref_path = ref_dir / ref_name
                write_encrypted_file(ref_path, raw_bytes)
                ref_url = f"/api/chats/{chat_id}/images/{ref_name}"

        mode = "i2v" if ref_path is not None else "t2v"
        user_msg = db.add_message(chat_id, "user", clean_prompt, message_type="normal")
        if ref_url:
            db.update_message_image(chat_id, int(user_msg["id"]), ref_url, "")
            user_msg["image_url"] = ref_url
        assistant_msg = db.add_message(chat_id, "assistant", "", message_type="normal")
        assistant_msg_id = int(assistant_msg["id"])

        overrides = _collect_video_overrides(body)
        _spawn_video_job(
            chat_id=chat_id,
            message_id=assistant_msg_id,
            prompt=clean_prompt,
            ref_image_path=ref_path,
            overrides=overrides,
            mode=mode,
        )
        return {
            "status": "pending",
            "mode": mode,
            "user_message": user_msg,
            "assistant_message": assistant_msg,
        }

    @router.post("/api/chats/{chat_id}/messages/{message_id}/animate")
    async def animate_message_image(
        chat_id: str,
        message_id: int,
        body: AnimateMessageRequest | None = None,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        """Ручная анимация сцены: I2V если у сообщения уже есть иллюстрация, иначе T2V по тексту сцены."""
        if video_gen_mgr is None:
            raise HTTPException(status_code=503, detail="Модуль генерации видео недоступен.")
        if not video_gen_mgr.enabled:
            raise HTTPException(
                status_code=400,
                detail="Генерация видео выключена. Включите её в Настройки → Модели → Локальная генерация видео (Wan).",
            )
        chat = db.get_chat(chat_id, user["id"])
        if not chat:
            raise HTTPException(status_code=404, detail="Чат не найден.")
        msg = db.get_message_by_id(chat_id, message_id)
        if not msg:
            raise HTTPException(status_code=404, detail="Сообщение не найдено.")

        ref_path: Path | None = None
        raw_img_urls = str(msg.get("image_url") or "").strip()
        if raw_img_urls and image_gen_mgr is not None:
            first_url = raw_img_urls.split("|", 1)[0].strip()
            safe_fname = Path(first_url.split("?", 1)[0]).name
            safe_chat = re.sub(r"[^a-zA-Z0-9_-]", "", str(chat_id)) or "chat"
            candidate = (image_gen_mgr.images_root / safe_chat / safe_fname).resolve()
            if candidate.exists() and image_gen_mgr.images_root in candidate.parents:
                ref_path = candidate

        mode = "i2v" if ref_path is not None else "t2v"

        custom_prompt = (body.custom_prompt if body else "").strip()
        if custom_prompt:
            used_prompt = custom_prompt
        elif str(msg.get("image_prompt") or "").strip():
            used_prompt = str(msg["image_prompt"]).strip()
        elif str(msg.get("content") or "").strip():
            raw_scene = re.sub(r"\s+", " ", str(msg["content"]).strip())
            used_prompt = f"cinematic atmospheric scene, smooth natural motion, soft lighting: {raw_scene[:380]}"
        else:
            used_prompt = "subtle natural cinematic motion, gentle camera movement, breathing, soft lighting"

        overrides = _collect_video_overrides(body)
        _spawn_video_job(
            chat_id=chat_id,
            message_id=message_id,
            prompt=used_prompt,
            ref_image_path=ref_path,
            overrides=overrides,
            mode=mode,
        )
        return {"status": "pending", "mode": mode, "message_id": message_id}

    @router.get("/api/chats/{chat_id}/messages/{message_id}/video-status")
    async def get_message_video_status(
        chat_id: str,
        message_id: int,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        chat = db.get_chat(chat_id, user["id"])
        if not chat:
            raise HTTPException(status_code=404, detail="Чат не найден.")
        if video_gen_mgr is None:
            return {"status": "idle", "active_count": 0}
        job = video_gen_mgr.get_job(chat_id, message_id)
        if job.get("status") == "idle":
            msg = db.get_message_by_id(chat_id, message_id)
            if msg and msg.get("video_url"):
                job = {
                    "status": "done",
                    "video_url": msg["video_url"],
                    "video_prompt": msg.get("video_prompt") or "",
                }
        return {**job, "active_count": video_gen_mgr.active_job_count(chat_id)}

    @router.post("/api/chats/{chat_id}/cancel-video-generation")
    async def cancel_chat_video_generation(
        chat_id: str,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if video_gen_mgr is None:
            raise HTTPException(status_code=503, detail="Модуль генерации видео недоступен.")
        chat = db.get_chat(chat_id, user["id"])
        if not chat:
            raise HTTPException(status_code=404, detail="Чат не найден.")
        cancelled_ids = await video_gen_mgr.cancel_chat_jobs(chat_id)
        return {"status": "cancelling", "cancelled_ids": cancelled_ids}

    @router.get("/api/chats/{chat_id}/videos/{filename}")
    async def serve_story_video(
        chat_id: str,
        filename: str,
        request: Request,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> Response:
        if video_gen_mgr is None:
            raise HTTPException(status_code=404, detail="Видео не найдено.")
        chat = db.get_chat(chat_id, user["id"])
        if not chat:
            raise HTTPException(status_code=404, detail="Чат не найден.")
        safe_name = Path(filename).name
        if not re.fullmatch(r"[a-zA-Z0-9_.-]+\.(mp4|webm)", safe_name, flags=re.IGNORECASE):
            raise HTTPException(status_code=400, detail="Некорректное имя файла.")
        safe_chat = re.sub(r"[^a-zA-Z0-9_-]", "", str(chat_id)) or "chat"
        target = (video_gen_mgr.videos_root / safe_chat / safe_name).resolve()
        if not target.exists() or video_gen_mgr.videos_root not in target.parents:
            raise HTTPException(status_code=404, detail="Видео не найдено.")
        media = "video/webm" if target.suffix.lower() == ".webm" else "video/mp4"
        try:
            raw = read_decrypted_file(target)
        except Exception:
            raise HTTPException(status_code=500, detail="Не удалось расшифровать видео.")

        total = len(raw)
        range_header = (request.headers.get("range") or "").strip()
        base_headers = {
            "Accept-Ranges": "bytes",
            "Cache-Control": "private, max-age=3600",
        }
        if not range_header:
            return Response(
                content=raw,
                media_type=media,
                headers={**base_headers, "Content-Length": str(total)},
            )

        m_range = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header, flags=re.IGNORECASE)
        if not m_range or total == 0:
            return Response(
                status_code=416,
                headers={**base_headers, "Content-Range": f"bytes */{total}"},
            )
        start_s, end_s = m_range.group(1), m_range.group(2)
        if not start_s and not end_s:
            return Response(
                status_code=416,
                headers={**base_headers, "Content-Range": f"bytes */{total}"},
            )
        if not start_s:
            suffix = int(end_s)
            if suffix <= 0:
                return Response(
                    status_code=416,
                    headers={**base_headers, "Content-Range": f"bytes */{total}"},
                )
            start = max(0, total - suffix)
            end = total - 1
        else:
            start = int(start_s)
            end = int(end_s) if end_s else total - 1
            if start >= total or end < start:
                return Response(
                    status_code=416,
                    headers={**base_headers, "Content-Range": f"bytes */{total}"},
                )
            end = min(end, total - 1)

        chunk = raw[start : end + 1]
        return Response(
            content=chunk,
            status_code=206,
            media_type=media,
            headers={
                **base_headers,
                "Content-Range": f"bytes {start}-{end}/{total}",
                "Content-Length": str(len(chunk)),
            },
        )

    return router
