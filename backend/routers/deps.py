from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from fastapi import HTTPException, Request, Response

from ..config import Settings
from ..database import ChatDatabase
from ..gemini_cli_engine import GeminiCLIManager
from ..llama_manager import LlamaServerManager
from ..llm_engine import BaseLLMEngine
from ..queue_manager import GenerationQueue
from ..services import ModelRouter, WorldStateWorker

SESSION_COOKIE = "llm_chat_session"
RECENT_STORY_WINDOW = 16
AUTO_SUMMARIZE_THRESHOLD = 10

import re as _re
from ..database import CURRENT_LEGAL_VERSION

from ..story_engine import STORY_TURN_MAX_TOKENS
_EMAIL_RE = _re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(raw: str, *, field_label: str = "Почта") -> str:
    email = (raw or "").strip().lower()
    if not email or len(email) > 120 or not _EMAIL_RE.match(email):
        raise HTTPException(
            status_code=400,
            detail=f"{field_label}: укажите корректный адрес электронной почты",
        )
    return email


def validate_password(password: str, *, label: str = "Пароль") -> str:
    pw = password or ""
    if len(pw) < 6:
        raise HTTPException(status_code=400, detail=f"{label} должен содержать минимум 6 символов")
    if len(pw) > 128:
        raise HTTPException(status_code=400, detail=f"{label} слишком длинный (максимум 128 символов)")
    return pw



def auto_title(text: str) -> str:
    clean = " ".join(text.strip().split())
    if len(clean) <= 44:
        return clean or "Новый чат"
    return clean[:44].rstrip() + "…"


def is_https(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", "")
    return request.url.scheme == "https" or proto.lower() == "https"


@dataclass
class AppContext:
    cfg: Settings
    db: ChatDatabase
    llm: BaseLLMEngine
    gen_queue: GenerationQueue
    llama_mgr: LlamaServerManager
    gemini_cli_mgr: GeminiCLIManager
    model_router: ModelRouter
    world_worker: WorldStateWorker
    image_gen_mgr: Any = None
    video_gen_mgr: Any = None
    _rate_buckets: dict[str, deque[float]] = field(default_factory=dict)

    @property
    def logic_llm(self) -> BaseLLMEngine:
        return self.model_router.logic_llm

    def client_ip(self, request: Request) -> str:
        xff = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        return xff or (request.client.host if request.client else "unknown")

    def check_rate_limit(self, bucket_key: str, max_calls: int, window_sec: int) -> None:
        now = time.monotonic()
        dq = self._rate_buckets.setdefault(bucket_key, deque())
        while dq and (now - dq[0]) > window_sec:
            dq.popleft()
        if len(dq) >= max_calls:
            raise HTTPException(
                status_code=429,
                detail="Слишком много запросов. Подождите немного и попробуйте снова.",
            )
        dq.append(now)

    def is_direct_localhost(self, request: Request) -> bool:
        host = request.client.host if request.client else ""
        if host not in {"127.0.0.1", "::1", "localhost"}:
            return False
        if (
            request.headers.get("x-forwarded-for")
            or request.headers.get("x-real-ip")
            or request.headers.get("forwarded")
        ):
            return False
        return True

    def require_localhost(self, request: Request) -> None:
        if not self.is_direct_localhost(request):
            raise HTTPException(
                status_code=403,
                detail=f"Для привязки или отвязки Google-аккаунта Gemini CLI откройте http://127.0.0.1:{self.cfg.port} на этом ПК. Через внешний туннель эта функция недоступна.",
            )

    def bind_user_gemini_context(self, user_id: str) -> dict[str, Any]:
        return self.model_router.bind_user_context(user_id)

    async def get_current_user(self, request: Request) -> dict[str, Any]:
        token = request.cookies.get(SESSION_COOKIE, "")
        user = self.db.get_user_by_session(token)
        if not user:
            raise HTTPException(status_code=401, detail="Требуется авторизация")
        self.bind_user_gemini_context(user["id"])
        return user

    def set_session_cookie(self, response: Response, request: Request, token: str) -> None:
        response.set_cookie(
            key=SESSION_COOKIE,
            value=token,
            httponly=True,
            samesite="lax",
            secure=is_https(request),
            max_age=self.cfg.session_ttl_hours * 3600,
            path="/",
        )
