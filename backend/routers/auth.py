from __future__ import annotations

import asyncio
import json
import re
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

def build_auth_router(ctx: AppContext) -> APIRouter:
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

    # ---------- Auth & Email Verification ----------

    async def _issue_and_send_code(
        email: str,
        purpose: str,
        *,
        user_id: str = "",
    ) -> dict[str, Any]:
        try:
            code = db.create_email_code(
                email,
                purpose,
                ttl_minutes=cfg.email_code_ttl_minutes,
                user_id=user_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc

        try:
            mail_res = await send_verification_code(cfg, email, purpose, code)
        except RuntimeError as exc:
            db.delete_email_code(email, purpose)
            raise HTTPException(status_code=500, detail=str(exc)) from exc

        return {
            "ok": True,
            "dev_mode": bool(mail_res.get("dev_mode")),
            "ttl_minutes": cfg.email_code_ttl_minutes,
        }

    @router.post("/api/auth/register/send-code")
    async def register_send_code(body: EmailOnlyRequest) -> dict[str, Any]:
        if not cfg.allow_registration:
            raise HTTPException(
                status_code=403,
                detail="Регистрация отключена администратором (ALLOW_REGISTRATION=false).",
            )
        email = _normalize_email(body.email)
        if db.get_user_by_email(email):
            raise HTTPException(
                status_code=409,
                detail="Аккаунт с такой электронной почтой уже зарегистрирован.",
            )
        return await _issue_and_send_code(email, "register")

    @router.post("/api/auth/register", status_code=201)
    async def register(
        body: RegisterRequest,
        request: Request,
        response: Response,
    ) -> dict[str, Any]:
        if not cfg.allow_registration:
            raise HTTPException(
                status_code=403,
                detail="Регистрация отключена администратором (ALLOW_REGISTRATION=false).",
            )
        email = _normalize_email(body.email)
        password = _validate_password(body.password)
        if db.get_user_by_email(email):
            raise HTTPException(
                status_code=409,
                detail="Аккаунт с такой электронной почтой уже зарегистрирован.",
            )
        ok, err = db.verify_email_code(email, "register", body.code, consume=True)
        if not ok:
            raise HTTPException(status_code=400, detail=err)

        try:
            user = db.create_user(email, password)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        # При регистрации пользователь уже подтвердил 18+ и условия использования
        user = db.accept_legal_consent(user["id"], CURRENT_LEGAL_VERSION) or user
        token = db.create_session(user["id"], ttl_hours=cfg.session_ttl_hours)
        _set_session_cookie(response, request, token)
        return {"user": user}

    @router.post("/api/auth/login")
    async def login(
        body: LoginRequest,
    ) -> dict[str, Any]:
        email = _normalize_email(body.email)
        if not body.password:
            raise HTTPException(status_code=400, detail="Введите пароль.")
        user = db.authenticate_user(email, body.password)
        if not user:
            raise HTTPException(
                status_code=401,
                detail="Неверная электронная почта или пароль.",
            )
        mail_info = await _issue_and_send_code(email, "login_2fa", user_id=user["id"])
        return {
            "requires_2fa": True,
            "email": email,
            "dev_mode": bool(mail_info.get("dev_mode")),
            "ttl_minutes": int(mail_info.get("ttl_minutes") or cfg.email_code_ttl_minutes),
        }

    @router.post("/api/auth/login/resend-2fa")
    async def login_resend_2fa(body: LoginRequest) -> dict[str, Any]:
        email = _normalize_email(body.email)
        if not body.password:
            raise HTTPException(status_code=400, detail="Введите пароль.")
        user = db.authenticate_user(email, body.password)
        if not user:
            raise HTTPException(
                status_code=401,
                detail="Неверная электронная почта или пароль.",
            )
        return await _issue_and_send_code(email, "login_2fa", user_id=user["id"])

    @router.post("/api/auth/login/verify-2fa")
    async def login_verify_2fa(
        body: Login2FAVerifyRequest,
        request: Request,
        response: Response,
    ) -> dict[str, Any]:
        email = _normalize_email(body.email)
        user = db.authenticate_user(email, body.password)
        if not user:
            raise HTTPException(
                status_code=401,
                detail="Сессия входа устарела или неверный пароль. Попробуйте войти заново.",
            )
        ok, err = db.verify_email_code(
            email,
            "login_2fa",
            body.code,
            user_id=user["id"],
            consume=True,
        )
        if not ok:
            raise HTTPException(status_code=400, detail=err)
        token = db.create_session(user["id"], ttl_hours=cfg.session_ttl_hours)
        _set_session_cookie(response, request, token)
        return {"user": user}

    @router.post("/api/auth/reset/send-code")
    async def reset_send_code(body: EmailOnlyRequest) -> dict[str, Any]:
        email = _normalize_email(body.email)
        user = db.get_user_by_email(email)
        if not user:
            raise HTTPException(
                status_code=404,
                detail="Аккаунт с такой электронной почтой не найден.",
            )
        return await _issue_and_send_code(email, "password_reset", user_id=user["id"])

    @router.post("/api/auth/reset/verify-code")
    async def reset_verify_code(body: ResetVerifyRequest) -> dict[str, bool]:
        email = _normalize_email(body.email)
        user = db.get_user_by_email(email)
        if not user:
            raise HTTPException(
                status_code=404,
                detail="Аккаунт с такой электронной почтой не найден.",
            )
        ok, err = db.verify_email_code(
            email,
            "password_reset",
            body.code,
            user_id=user["id"],
            consume=False,
        )
        if not ok:
            raise HTTPException(status_code=400, detail=err)
        return {"ok": True}

    @router.post("/api/auth/reset/confirm")
    async def reset_confirm(
        body: ResetConfirmRequest,
        request: Request,
        response: Response,
    ) -> dict[str, Any]:
        email = _normalize_email(body.email)
        new_password = _validate_password(body.new_password, label="Новый пароль")
        user = db.get_user_by_email(email)
        if not user:
            raise HTTPException(
                status_code=404,
                detail="Аккаунт с такой электронной почтой не найден.",
            )
        ok, err = db.verify_email_code(
            email,
            "password_reset",
            body.code,
            user_id=user["id"],
            consume=True,
        )
        if not ok:
            raise HTTPException(status_code=400, detail=err)

        db.set_user_password(user["id"], new_password)
        token = db.create_session(user["id"], ttl_hours=cfg.session_ttl_hours)
        _set_session_cookie(response, request, token)
        return {"user": user}

    @router.post("/api/auth/logout")
    async def logout(request: Request, response: Response) -> dict[str, bool]:
        token = request.cookies.get(SESSION_COOKIE, "")
        db.delete_session(token)
        response.delete_cookie(SESSION_COOKIE, path="/")
        return {"ok": True}

    @router.get("/api/auth/me")
    async def me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        return {"user": user}

    @router.post("/api/auth/accept-legal")
    async def accept_legal(
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        updated = db.accept_legal_consent(user["id"], CURRENT_LEGAL_VERSION)
        if not updated:
            raise HTTPException(status_code=404, detail="Пользователь не найден")
        return {"user": updated}

    @router.patch("/api/auth/profile")
    async def update_profile(
        body: UpdateProfileRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if body.avatar_url is not None and body.avatar_url != "":
            allowed_prefixes = (
                "data:image/png;base64,",
                "data:image/jpeg;base64,",
                "data:image/webp;base64,",
            )
            if not body.avatar_url.startswith(allowed_prefixes):
                raise HTTPException(
                    status_code=400,
                    detail="Неподдерживаемый формат аватара (используйте PNG, JPEG или WebP).",
                )
        updated = db.update_user_profile(
            user["id"],
            avatar_url=body.avatar_url,
        )
        if not updated:
            raise HTTPException(status_code=404, detail="Пользователь не найден")
        return {"user": updated}

    @router.post("/api/auth/email/send-old-code")
    async def email_send_old_code(
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        current_email = _normalize_email(user["username"], field_label="Текущая почта")
        return await _issue_and_send_code(
            current_email,
            "email_change_old",
            user_id=user["id"],
        )

    @router.post("/api/auth/email/send-new-code")
    async def email_send_new_code(
        body: SendNewEmailCodeRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        new_email = _normalize_email(body.new_email, field_label="Новая почта")
        if new_email == user["username"].strip().lower():
            raise HTTPException(
                status_code=400,
                detail="Новая почта совпадает с текущей.",
            )
        if db.get_user_by_email(new_email):
            raise HTTPException(
                status_code=409,
                detail="Эта электронная почта уже используется другим аккаунтом.",
            )
        return await _issue_and_send_code(
            new_email,
            "email_change_new",
            user_id=user["id"],
        )

    @router.post("/api/auth/email/change")
    async def change_email(
        body: ChangeEmailRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        current_email = _normalize_email(user["username"], field_label="Текущая почта")
        new_email = _normalize_email(body.new_email, field_label="Новая почта")
        if new_email == current_email:
            raise HTTPException(
                status_code=400,
                detail="Новая почта совпадает с текущей.",
            )
        if db.get_user_by_email(new_email):
            raise HTTPException(
                status_code=409,
                detail="Эта электронная почта уже используется другим аккаунтом.",
            )

        ok_old, err_old = db.verify_email_code(
            current_email,
            "email_change_old",
            body.old_code,
            user_id=user["id"],
            consume=False,
        )
        if not ok_old:
            raise HTTPException(status_code=400, detail=f"Код со старой почты: {err_old}")

        ok_new, err_new = db.verify_email_code(
            new_email,
            "email_change_new",
            body.new_code,
            user_id=user["id"],
            consume=False,
        )
        if not ok_new:
            raise HTTPException(status_code=400, detail=f"Код с новой почты: {err_new}")

        db.verify_email_code(current_email, "email_change_old", body.old_code, user_id=user["id"], consume=True)
        db.verify_email_code(new_email, "email_change_new", body.new_code, user_id=user["id"], consume=True)

        try:
            updated = db.update_user_email(user["id"], new_email)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if not updated:
            raise HTTPException(status_code=404, detail="Пользователь не найден")
        return {"user": updated}

    @router.post("/api/auth/password/send-code")
    async def password_send_code(
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        current_email = _normalize_email(user["username"], field_label="Текущая почта")
        return await _issue_and_send_code(
            current_email,
            "password_change",
            user_id=user["id"],
        )

    @router.post("/api/auth/password")
    async def change_password(
        body: ChangePasswordRequest,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, bool]:
        current_email = _normalize_email(user["username"], field_label="Текущая почта")
        new_password = _validate_password(body.new_password, label="Новый пароль")
        ok, err = db.verify_email_code(
            current_email,
            "password_change",
            body.code,
            user_id=user["id"],
            consume=True,
        )
        if not ok:
            raise HTTPException(status_code=400, detail=err)
        db.set_user_password(user["id"], new_password)
        return {"ok": True}


    return router
