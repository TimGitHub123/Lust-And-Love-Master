from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse, StreamingResponse

from ..auth import verify_password
from ..config import Settings
from ..crypto import read_decrypted_file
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

def build_models_router(ctx: AppContext) -> APIRouter:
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

    @router.get("/api/health")
    async def health() -> dict[str, Any]:
        engine_info = llm.info()
        llama_info = await llama_mgr.get_status()
        active_or_last = llama_info["active_model"] or db.get_app_state("last_llama_model")
        if active_or_last:
            engine_info["model"] = Path(active_or_last).name
        return {
            "status": "ok",
            "engine": engine_info,
            "llama": {
                "available": llama_info["available"],
                "status": llama_info["status"],
                "active_model": llama_info["active_model"],
                "error": llama_info["error"],
            },
            "gemini_cli": {
                "enabled": gemini_cli_mgr.enabled,
                "active": gemini_cli_mgr.is_active(),
                "model": gemini_cli_mgr.model,
            },
            "queue": gen_queue.stats(),
            "worker": world_worker.stats(),
            "image_gen": {
                "enabled": bool(image_gen_mgr.enabled) if image_gen_mgr else False,
                "auto_generate_in_story": bool(image_gen_mgr.is_auto_enabled()) if image_gen_mgr else False,
            },
            "auth": {"allow_registration": cfg.allow_registration},
            "defaults": {
                "system_prompt": cfg.default_system_prompt,
                "temperature": cfg.default_temperature,
                "max_tokens": cfg.default_max_tokens,
                "top_p": cfg.default_top_p,
            },
        }

    # ---------- Llama-server Model Manager ----------

    def _shared_llama_model(st: dict[str, Any]) -> str:
        return str(st.get("active_model") or db.get_app_state("last_llama_model") or "")

    @router.get("/api/llama/status")
    async def llama_status(
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        st = await llama_mgr.get_status()
        shared = _shared_llama_model(st)
        st["user_preferred_model"] = shared
        st["current_model"] = shared
        return st

    @router.post("/api/llama/profiles")
    async def save_llama_profile(
        body: LlamaProfileRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        db.set_model_profile(body.model_key, body.launch_args)
        st = await llama_mgr.get_status()
        shared = _shared_llama_model(st)
        st["user_preferred_model"] = shared
        st["current_model"] = shared
        return st

    @router.post("/api/llama/switch")
    async def switch_llama_model(
        body: LlamaSwitchRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        try:
            st = await llama_mgr.start_or_restart(body.model_key, body.launch_args)
            db.set_app_state("last_llama_model", body.model_key)
            st["user_preferred_model"] = body.model_key
            st["current_model"] = body.model_key
            return st
        except (ValueError, RuntimeError) as exc:
            status_payload = await llama_mgr.get_status()
            shared = _shared_llama_model(status_payload)
            status_payload["user_preferred_model"] = shared
            status_payload["current_model"] = shared
            raise HTTPException(
                status_code=400,
                detail={"message": str(exc), "llama": status_payload},
            ) from exc

    @router.post("/api/llama/activate-user-model")
    async def activate_user_model(
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if cfg.llm_backend == "mock":
            return {"switched": False, "reason": "mock_backend"}
        q_stats = gen_queue.stats()
        if q_stats.get("active", 0) > 0 or q_stats.get("queued", 0) > 0:
            return {"switched": False, "reason": "generation_busy"}
        if image_gen_mgr is not None and (image_gen_mgr._gpu_lock.locked() or image_gen_mgr._status in ("starting", "generating")):
            return {"switched": False, "reason": "image_gen_busy"}
        return await llama_mgr.ensure_user_model(user["id"])

    @router.post("/api/llama/stop")
    async def stop_llama_server(
        _: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        return await llama_mgr.stop()


    @router.get("/api/system/worker-status")
    async def get_worker_status(
        _: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        return {
            "world_state_worker": world_worker.stats(),
            "generation_queue": gen_queue.stats(),
        }

    # ---------- Global User Settings ----------

    @router.get("/api/settings/global")
    async def get_global_settings(
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, str]:
        return {
            "global_system_prompt": db.get_user_global_system_prompt(user["id"]),
        }

    @router.patch("/api/settings/global")
    async def update_global_settings(
        body: GlobalSettingsUpdateRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, str]:
        saved = db.set_user_global_system_prompt(user["id"], body.global_system_prompt)
        return {"global_system_prompt": saved}


    # ---------- Гибридный ИИ: Gemini CLI (слой логики и мира) ----------
    @router.get("/api/gemini-cli/status")
    async def gemini_cli_status(
        request: Request,
        _: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        st = gemini_cli_mgr.get_status()
        st["is_localhost"] = _is_direct_localhost(request)
        return st

    @router.patch("/api/gemini-cli/settings")
    async def gemini_cli_update_settings(
        body: GeminiCLISettingsRequest,
        request: Request,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        try:
            cur_prefs = db.get_user_gemini_prefs(user["id"])
            prev_svc = str(cur_prefs.get("api_service") or "gemini").strip().lower()
            clean_service = validate_service_id(body.api_service) if body.api_service is not None else None
            target_svc = clean_service or (prev_svc if prev_svc in SUPPORTED_API_SERVICE_IDS else "gemini")

            clean_model = validate_model_id(body.model, service=target_svc) if body.model is not None else None
            if clean_service is not None and clean_service != prev_svc and clean_model is None:
                clean_model = SERVICE_DEFAULT_MODEL.get(target_svc, "")
            clean_proxy = validate_proxy_url(body.proxy) if body.proxy is not None else None
            clean_mode = None
            if body.api_mode is not None:
                clean_mode = body.api_mode.strip().lower()
                if clean_mode not in ("server", "personal"):
                    raise ValueError("Режим API должен быть 'server' или 'personal'.")

            # Если передан api_key напрямую (для обратной совместимости), сохраняем его в личные секреты пользователя
            new_secret_id = body.selected_secret_id
            if body.api_key is not None and body.api_key.strip():
                validated_key = validate_api_key(body.api_key, service=target_svc)
                created = db.add_user_api_secret(
                    user["id"],
                    service=target_svc,
                    api_key=validated_key,
                    label=get_service_meta(target_svc)["short_name"] + " API",
                    make_active=True,
                )
                new_secret_id = created["id"]
            elif new_secret_id:
                # get_active_user_api_secret возвращает текущий ключ, если указанный
                # не найден. Проверяем точное совпадение до изменения настроек.
                selected = db.get_active_user_api_secret(
                    user["id"], service=target_svc, secret_id=new_secret_id
                )
                if not selected or selected["id"] != new_secret_id:
                    raise ValueError("Выбранный API-ключ не найден для этого сервиса.")
                activated = db.set_active_user_api_secret(user["id"], new_secret_id)
                if not activated:
                    raise ValueError("Выбранный API-ключ не найден в разделе «Секреты».")
            elif clean_service is not None and clean_service != prev_svc:
                # При смене сервиса подтягиваем активный ключ нового сервиса (если есть)
                svc_secret = db.get_active_user_api_secret(user["id"], service=target_svc)
                new_secret_id = svc_secret["id"] if svc_secret else ""

            eff_mode = clean_mode or str(cur_prefs.get("api_mode") or "server").strip().lower()
            db.update_user_gemini_prefs(
                user["id"],
                api_service=clean_service,
                api_mode=clean_mode,
                enabled=body.enabled,
                auto_switch=body.auto_switch,
                model=clean_model,
                personal_proxy=clean_proxy if eff_mode == "personal" else None,
                selected_secret_id=new_secret_id,
            )
            # Статус и ошибки менеджера привязаны к текущей паре сервис/ключ.
            _bind_user_gemini_context(user["id"])
            server_proxy_changed = clean_proxy is not None and eff_mode == "server"
            if server_proxy_changed:
                gemini_cli_mgr.set_server_proxy(target_svc, clean_proxy)
            if server_proxy_changed or body.enabled or target_svc != prev_svc:
                gemini_cli_mgr.runtime_engine = "gemini"
                gemini_cli_mgr.last_error = ""
            elif body.model is not None:
                gemini_cli_mgr.last_error = ""
                if body.auto_switch is False:
                    gemini_cli_mgr.runtime_engine = "gemini"

            st = gemini_cli_mgr.get_status()
            st["is_localhost"] = _is_direct_localhost(request)
            return st
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/api/gemini-cli/test")
    async def gemini_cli_test(
        request: Request,
        body: GeminiTestRequest | None = None,
        _: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        _check_rate_limit(f"gemini_test:{_client_ip(request)}", max_calls=10, window_sec=120)
        try:
            return await gemini_cli_mgr.test_connection(model=body.model if body else None)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/api/gemini-cli/models")
    async def gemini_cli_models(
        request: Request,
        _: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        _check_rate_limit(f"gemini_models:{_client_ip(request)}", max_calls=10, window_sec=120)
        try:
            meta = await gemini_cli_mgr.list_available_models_with_meta()
            st = gemini_cli_mgr.get_status()
            return {
                "models": meta["models"],
                "plan": meta["plan"],
                "filtered_out_count": meta["filtered_out_count"],
                "filtered_legacy": meta["filtered_legacy"],
                "filtered_paid": meta["filtered_paid"],
                "current": gemini_cli_mgr.effective_model(),
                "effective_model": st.get("effective_model", gemini_cli_mgr.effective_model()),
                "auto_switch": bool(st.get("auto_switch", True)),
            }
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---------- Личные API-ключи (вкладка «Секреты», v4.6.0) ----------
    @router.get("/api/secrets")
    async def list_api_secrets(
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        return {
            "services": SUPPORTED_API_SERVICES,
            "secrets": db.list_user_api_secrets(user["id"]),
        }

    @router.post("/api/secrets")
    async def create_api_secret(
        body: ApiSecretCreateRequest,
        request: Request,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        svc = (body.service or "gemini").strip().lower()
        if svc not in SUPPORTED_API_SERVICE_IDS:
            raise HTTPException(status_code=400, detail="Выбранный сервис пока не поддерживается.")
        try:
            clean_key = validate_api_key(body.api_key)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        created = db.add_user_api_secret(
            user["id"],
            service=svc,
            api_key=clean_key,
            label=body.label,
            make_active=body.make_active,
        )
        _bind_user_gemini_context(user["id"])
        st = gemini_cli_mgr.get_status()
        st["is_localhost"] = _is_direct_localhost(request)
        return {
            "secret": created,
            "secrets": db.list_user_api_secrets(user["id"]),
            "gemini_status": st,
        }

    @router.post("/api/secrets/{secret_id}/activate")
    async def activate_api_secret(
        secret_id: str,
        request: Request,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        updated = db.set_active_user_api_secret(user["id"], secret_id)
        if not updated:
            raise HTTPException(status_code=404, detail="API-ключ не найден.")
        _bind_user_gemini_context(user["id"])
        st = gemini_cli_mgr.get_status()
        st["is_localhost"] = _is_direct_localhost(request)
        return {
            "secret": updated,
            "secrets": db.list_user_api_secrets(user["id"]),
            "gemini_status": st,
        }

    @router.delete("/api/secrets/{secret_id}")
    async def delete_api_secret(
        secret_id: str,
        request: Request,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        deleted = db.delete_user_api_secret(user["id"], secret_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="API-ключ не найден.")
        _bind_user_gemini_context(user["id"])
        st = gemini_cli_mgr.get_status()
        st["is_localhost"] = _is_direct_localhost(request)
        return {
            "deleted": True,
            "secrets": db.list_user_api_secrets(user["id"]),
            "gemini_status": st,
        }

    @router.post("/api/gemini-cli/probe")
    async def gemini_cli_probe(
        request: Request,
        auto: bool = False,
        _: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        _check_rate_limit(
            f"gemini_probe:{'auto' if auto else 'manual'}:{_client_ip(request)}",
            max_calls=12 if auto else 6,
            window_sec=120,
        )
        try:
            st = await gemini_cli_mgr.probe_models(if_stale_seconds=120.0 if auto else 0.0)
            st["is_localhost"] = _is_direct_localhost(request)
            return st
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/api/gemini-cli/logout")
    async def gemini_cli_logout(
        request: Request,
        _: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        _require_localhost(request)
        st = gemini_cli_mgr.logout_google_account()
        st["is_localhost"] = True
        return st


    # ---------- Локальная генерация изображений (ComfyUI + Qwen-Image 2.1) ----------

    @router.get("/api/image-gen/status")
    async def image_gen_status(
        _: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if image_gen_mgr is None:
            raise HTTPException(status_code=503, detail="Модуль генерации изображений недоступен.")
        return await image_gen_mgr.get_status()

    @router.patch("/api/image-gen/settings")
    async def image_gen_update_settings(
        body: ImageGenSettingsRequest,
        _: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if image_gen_mgr is None:
            raise HTTPException(status_code=503, detail="Модуль генерации изображений недоступен.")
        patch_data = body.model_dump(exclude_none=True)
        prev_enabled = bool(image_gen_mgr.get_settings().get("enabled", False))
        image_gen_mgr.update_settings(patch_data)

        if "enabled" in patch_data:
            new_enabled = bool(patch_data["enabled"])
            if new_enabled and not prev_enabled:
                if image_gen_mgr._status not in ("running", "starting", "generating"):
                    image_gen_mgr._status = "starting"
                    image_gen_mgr._last_error = ""

                    async def _bg_start() -> None:
                        try:
                            await image_gen_mgr.start()
                        except Exception:
                            pass

                    asyncio.create_task(_bg_start())
            elif not new_enabled:
                await image_gen_mgr.stop()

        return await image_gen_mgr.get_status()

    @router.post("/api/image-gen/start")
    async def image_gen_start(
        _: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if image_gen_mgr is None:
            raise HTTPException(status_code=503, detail="Модуль генерации изображений недоступен.")
        try:
            return await image_gen_mgr.start()
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/api/image-gen/stop")
    async def image_gen_stop(
        _: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if image_gen_mgr is None:
            raise HTTPException(status_code=503, detail="Модуль генерации изображений недоступен.")
        return await image_gen_mgr.stop()

    @router.post("/api/image-gen/test")
    async def image_gen_test(
        body: ImageGenTestRequest,
        _: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if image_gen_mgr is None:
            raise HTTPException(status_code=503, detail="Модуль генерации изображений недоступен.")
        dest = image_gen_mgr.images_root / "_test" / "test_preview.png"
        try:
            res = await image_gen_mgr.generate_image(
                body.prompt,
                dest,
                allow_when_disabled=True,
                skip_cooldown=False,
            )
            return {
                "ok": True,
                "image_url": f"/api/image-gen/test-preview?t={int(time.time())}",
                "bytes": res.get("bytes", 0),
                "status": await image_gen_mgr.get_status(),
            }
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/api/image-gen/test-preview")
    async def image_gen_test_preview(
        _: dict[str, Any] = Depends(get_current_user),
    ) -> Response:
        if image_gen_mgr is None:
            raise HTTPException(status_code=404, detail="Тестовое изображение не найдено.")
        dest = image_gen_mgr.images_root / "_test" / "test_preview.png"
        if not dest.exists():
            raise HTTPException(status_code=404, detail="Тестовое изображение не найдено.")
        try:
            raw = read_decrypted_file(dest)
        except Exception:
            raise HTTPException(status_code=500, detail="Не удалось расшифровать тестовое изображение.")
        return Response(content=raw, media_type="image/png", headers={"Cache-Control": "no-store"})

    # ---------- Локальная генерация видео (ComfyUI + Wan 2.2 TI2V-5B / Wan 2.1 1.3B) ----------

    @router.get("/api/video-gen/status")
    async def video_gen_status(
        _: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if video_gen_mgr is None:
            raise HTTPException(status_code=503, detail="Модуль генерации видео недоступен.")
        return await video_gen_mgr.get_status()

    @router.patch("/api/video-gen/settings")
    async def video_gen_update_settings(
        body: VideoGenSettingsRequest,
        _: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if video_gen_mgr is None:
            raise HTTPException(status_code=503, detail="Модуль генерации видео недоступен.")
        patch_data = body.model_dump(exclude_none=True)
        video_gen_mgr.update_settings(patch_data)
        return await video_gen_mgr.get_status()

    return router
