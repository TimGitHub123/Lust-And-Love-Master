from __future__ import annotations

import asyncio
import contextvars
import hashlib
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, AsyncIterator

import httpx

from .llm_engine import BaseLLMEngine

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None  # type: ignore[assignment]

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_API_SERVICE = "gemini"

SUPPORTED_API_SERVICES: list[dict[str, Any]] = [
    {
        "id": "gemini",
        "name": "Google Gemini (AI Studio)",
        "short_name": "Gemini",
        "transport": "gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/models",
        "key_placeholder": "AIzaSy… (ключ из aistudio.google.com/apikey)",
        "docs_url": "https://aistudio.google.com/apikey",
        "rate_limit_url": "https://aistudio.google.com/rate-limit",
        "free_limits_summary": "Бесплатный доступ зависит от проекта · модели и лимиты проверяются через каталог Google Gemini",
        "env_vars": ["SERVER_GEMINI_API_KEY", "GEMINI_API_KEY"],
        "proxy_env_vars": ["SERVER_GEMINI_PROXY", "GEMINI_API_PROXY"],
        "proxy_hint": "В ряде регионов для Google AI Studio требуется HTTP/SOCKS5-прокси.",
        "setup_steps": [
            "Откройте aistudio.google.com/apikey и войдите в Google-аккаунт (при необходимости через VPN).",
            "Нажмите «Create API key» (Создать ключ API) и выберите новый или существующий проект.",
            "Скопируйте ключ (начинается с AIzaSy…) и добавьте его во вкладке «Секреты» для сервиса Google Gemini.",
        ],
    },
    {
        "id": "groq",
        "name": "Groq (LPU Cloud)",
        "short_name": "Groq",
        "transport": "openai",
        "base_url": "https://api.groq.com/openai/v1",
        "key_placeholder": "gsk_… (ключ из console.groq.com/keys)",
        "docs_url": "https://console.groq.com/keys",
        "rate_limit_url": "https://console.groq.com/docs/rate-limits",
        "free_limits_summary": "Бесплатно без карты · до ~500 ток/с · 30 RPM / 1 000–14 400 RPD (GPT-OSS-120B, Qwen 3.8, Llama 3.3 70B)",
        "env_vars": ["SERVER_GROQ_API_KEY", "GROQ_API_KEY"],
        "proxy_env_vars": ["SERVER_GROQ_PROXY", "GROQ_API_PROXY"],
        "proxy_hint": "Обычно работает напрямую; при блокировке можно указать прокси.",
        "setup_steps": [
            "Перейдите на console.groq.com и войдите через Google, GitHub или email (карта не нужна).",
            "Откройте раздел API Keys (console.groq.com/keys) и нажмите «Create API Key».",
            "Задайте любое имя, скопируйте ключ (начинается с gsk_…) и сохраните во вкладке «Секреты» → Groq.",
        ],
    },
    {
        "id": "mistral",
        "name": "Mistral AI (La Plateforme)",
        "short_name": "Mistral",
        "transport": "openai",
        "base_url": "https://api.mistral.ai/v1",
        "key_placeholder": "Ключ из console.mistral.ai/api-keys",
        "docs_url": "https://console.mistral.ai/api-keys",
        "rate_limit_url": "https://docs.mistral.ai/models",
        "free_limits_summary": "План Experiment бесплатно без карты (подтверждение по SMS) · до ~2 000 RPD · отличный русский",
        "env_vars": ["SERVER_MISTRAL_API_KEY", "MISTRAL_API_KEY"],
        "proxy_env_vars": ["SERVER_MISTRAL_PROXY", "MISTRAL_API_PROXY"],
        "proxy_hint": "Обычно доступен без VPN.",
        "setup_steps": [
            "Зарегистрируйтесь на console.mistral.ai и выберите бесплатный план «Experiment» (подтвердите номер телефона, карта не требуется).",
            "Откройте «API Keys» (console.mistral.ai/api-keys) и нажмите «Create new key».",
            "Скопируйте ключ и добавьте во вкладке «Секреты» → Mistral AI.",
        ],
    },
    {
        "id": "openrouter",
        "name": "OpenRouter (Free Models)",
        "short_name": "OpenRouter",
        "transport": "openai",
        "base_url": "https://openrouter.ai/api/v1",
        "key_placeholder": "sk-or-v1-… (ключ из openrouter.ai/keys)",
        "docs_url": "https://openrouter.ai/keys",
        "rate_limit_url": "https://openrouter.ai/pricing",
        "free_limits_summary": "25+ бесплатных :free моделей без карты · 20 RPM / 50 RPD (1 000 RPD при пополнении $10+)",
        "env_vars": ["SERVER_OPENROUTER_API_KEY", "OPENROUTER_API_KEY"],
        "proxy_env_vars": ["SERVER_OPENROUTER_PROXY", "OPENROUTER_API_PROXY"],
        "proxy_hint": "Работает без VPN; в каскаде используются только бесплатные модели с суффиксом :free.",
        "setup_steps": [
            "Войдите на openrouter.ai (через Google, GitHub или email — карта не требуется).",
            "Перейдите в раздел Keys (openrouter.ai/keys) и нажмите «Create API Key».",
            "Скопируйте ключ (начинается с sk-or-v1-…) и сохраните во вкладке «Секреты» → OpenRouter.",
            "При желании включите в настройках приватности OpenRouter допуск к бесплатным провайдерам (Settings → Privacy).",
        ],
    },
    {
        "id": "nvidia",
        "name": "NVIDIA NIM (Build)",
        "short_name": "NVIDIA",
        "transport": "openai",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "key_placeholder": "nvapi-… (ключ из build.nvidia.com)",
        "docs_url": "https://build.nvidia.com/explore/discover",
        "rate_limit_url": "https://build.nvidia.com/explore/discover",
        "free_limits_summary": "1 000+ бесплатных API-кредитов без карты · ~40 RPM (Nemotron Super 49B, Llama 3.3 70B, Qwen 2.5 72B)",
        "env_vars": ["SERVER_NVIDIA_API_KEY", "NVIDIA_API_KEY"],
        "proxy_env_vars": ["SERVER_NVIDIA_PROXY", "NVIDIA_API_PROXY"],
        "proxy_hint": "При региональных ограничениях может потребоваться прокси.",
        "setup_steps": [
            "Откройте build.nvidia.com и войдите или создайте бесплатный аккаунт NVIDIA Developer (карта не нужна).",
            "Выберите любую текстовую модель (например, Llama 3.3 70B) и нажмите «Get API Key» → «Generate Key».",
            "Скопируйте ключ (начинается с nvapi-…) и добавьте во вкладке «Секреты» → NVIDIA NIM.",
        ],
    },
]
SUPPORTED_API_SERVICE_MAP: dict[str, dict[str, Any]] = {s["id"]: s for s in SUPPORTED_API_SERVICES}
SUPPORTED_API_SERVICE_IDS: set[str] = set(SUPPORTED_API_SERVICE_MAP.keys())

# Персональный контекст настроек API для текущего HTTP-запроса (v4.6.0+)
active_gemini_user_ctx: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "active_gemini_user_ctx", default=None
)

GEMINI_MODEL_META: dict[str, dict[str, str]] = {
    # --- Google Gemini ---
    "gemini-4-hydrogen": {
        "short": "G-4 Hydro",
        "tier": "free",
        "context": "1M",
        "max_output": "1M",
        "hint": "Новейшая 4.0 · сильная логика",
    },
    "gemini-3.8-flash": {
        "short": "G-3.8 Flash",
        "tier": "free",
        "context": "1M",
        "max_output": "64K",
        "hint": "Умная Flash · агенты и правила",
    },
    "gemini-3.6-flash": {
        "short": "G-3.6 Flash",
        "tier": "free",
        "context": "1M",
        "max_output": "64K",
        "hint": "Сбалансированная Flash",
    },
    "gemini-3.5-flash-lite": {
        "short": "G-3.5 Lite",
        "tier": "free",
        "context": "1M",
        "max_output": "64K",
        "hint": "Самая быстрая · макс. квота",
    },
    "gemini-3.1-flash-lite": {
        "short": "G-3.1 Lite",
        "tier": "free",
        "context": "1M",
        "max_output": "64K",
        "hint": "Лёгкая Flash-Lite",
    },
    "gemini-4-neon": {
        "short": "G-4 Neon",
        "tier": "paid",
        "context": "1M",
        "max_output": "1M",
        "hint": "Только платный биллинг",
    },
    "gemini-4-carbon": {
        "short": "G-4 Carbon",
        "tier": "paid",
        "context": "1M",
        "max_output": "1M",
        "hint": "Только платный биллинг",
    },
    # --- Groq ---
    "openai/gpt-oss-120b": {
        "short": "GPT-OSS 120B",
        "tier": "free",
        "context": "128K",
        "max_output": "32K",
        "hint": "Флагман Groq · 1 000 RPD",
    },
    "qwen/qwen3.8-27b": {
        "short": "Qwen 3.8 27B",
        "tier": "free",
        "context": "128K",
        "max_output": "32K",
        "hint": "Сильная логика и русский · 1 000 RPD",
    },
    "llama-3.3-70b-versatile": {
        "short": "Llama 3.3 70B",
        "tier": "free",
        "context": "128K",
        "max_output": "32K",
        "hint": "Универсальная 70B · высокая скорость",
    },
    "openai/gpt-oss-20b": {
        "short": "GPT-OSS 20B",
        "tier": "free",
        "context": "128K",
        "max_output": "32K",
        "hint": "Быстрая · 1 000 RPD",
    },
    "llama-3.1-8b-instant": {
        "short": "Llama 3.1 8B",
        "tier": "free",
        "context": "128K",
        "max_output": "8K",
        "hint": "Мгновенная · до 14 400 RPD",
    },
    # --- Mistral AI ---
    "mistral-large-latest": {
        "short": "Mistral Large",
        "tier": "free",
        "context": "128K",
        "max_output": "32K",
        "hint": "Флагман Mistral · сильный русский",
    },
    "mistral-medium-latest": {
        "short": "Mistral Med",
        "tier": "free",
        "context": "128K",
        "max_output": "32K",
        "hint": "Баланс качества и скорости",
    },
    "mistral-small-latest": {
        "short": "Mistral Small",
        "tier": "free",
        "context": "128K",
        "max_output": "32K",
        "hint": "Быстрая · высокий лимит",
    },
    "open-mistral-nemo": {
        "short": "Mistral Nemo",
        "tier": "free",
        "context": "128K",
        "max_output": "16K",
        "hint": "Лёгкая мультиязычная 12B",
    },
    "ministral-8b-latest": {
        "short": "Ministral 8B",
        "tier": "free",
        "context": "128K",
        "max_output": "16K",
        "hint": "Сверхбыстрый резерв 8B",
    },
    # --- OpenRouter (:free) ---
    "z-ai/glm-5.3:free": {
        "short": "GLM-5.3 Free",
        "tier": "free",
        "context": "1M",
        "max_output": "64K",
        "hint": "Топ бесплатная модель · 1M контекст",
    },
    "nvidia/nemotron-3-ultra-550b-a55b:free": {
        "short": "Nemotron 550B",
        "tier": "free",
        "context": "1M",
        "max_output": "64K",
        "hint": "Мощная MoE 550B · 1M контекст",
    },
    "google/gemma-4-31b-it:free": {
        "short": "Gemma 4 31B",
        "tier": "free",
        "context": "262K",
        "max_output": "32K",
        "hint": "Новая Gemma 4 31B · 262K",
    },
    "nvidia/nemotron-3.5-super-vl:free": {
        "short": "Nemotron 3.5",
        "tier": "free",
        "context": "1M",
        "max_output": "32K",
        "hint": "Сильная 1M модель",
    },
    "openrouter/free": {
        "short": "OR Auto Free",
        "tier": "free",
        "context": "200K",
        "max_output": "32K",
        "hint": "Автороутер лучших :free моделей",
    },
    # --- NVIDIA NIM ---
    "nvidia/llama-3.3-nemotron-super-49b-v1": {
        "short": "Nemotron 49B",
        "tier": "free",
        "context": "128K",
        "max_output": "32K",
        "hint": "Топ логика NVIDIA · 49B",
    },
    "meta/llama-3.3-70b-instruct": {
        "short": "Llama 3.3 70B",
        "tier": "free",
        "context": "128K",
        "max_output": "32K",
        "hint": "Сильная 70B Instruct",
    },
    "qwen/qwen2.5-72b-instruct": {
        "short": "Qwen 2.5 72B",
        "tier": "free",
        "context": "128K",
        "max_output": "16K",
        "hint": "Отличный русский · 72B",
    },
    "mistralai/mistral-large-2-instruct": {
        "short": "Mistral L2",
        "tier": "free",
        "context": "128K",
        "max_output": "16K",
        "hint": "Mistral Large 2 на GPU NVIDIA",
    },
    "meta/llama-3.1-8b-instruct": {
        "short": "Llama 3.1 8B",
        "tier": "free",
        "context": "128K",
        "max_output": "8K",
        "hint": "Быстрый резерв 8B",
    },
}

# Порядок качества бесплатных моделей (сверху вниз) для автопереключения по каждому сервису
SERVICE_RECOMMENDED_MODELS: dict[str, list[str]] = {
    "gemini": [
        "gemini-3.8-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
    ],
    "groq": [
        "openai/gpt-oss-120b",
        "qwen/qwen3.8-27b",
        "llama-3.3-70b-versatile",
        "openai/gpt-oss-20b",
        "llama-3.1-8b-instant",
    ],
    "mistral": [
        "mistral-large-latest",
        "mistral-medium-latest",
        "mistral-small-latest",
        "open-mistral-nemo",
        "ministral-8b-latest",
    ],
    "openrouter": [
        "z-ai/glm-5.3:free",
        "nvidia/nemotron-3-ultra-550b-a55b:free",
        "google/gemma-4-31b-it:free",
        "nvidia/nemotron-3.5-super-vl:free",
        "openrouter/free",
    ],
    "nvidia": [
        "nvidia/llama-3.3-nemotron-super-49b-v1",
        "meta/llama-3.3-70b-instruct",
        "qwen/qwen2.5-72b-instruct",
        "mistralai/mistral-large-2-instruct",
        "meta/llama-3.1-8b-instruct",
    ],
}

SERVICE_DEFAULT_MODEL: dict[str, str] = {
    "gemini": DEFAULT_GEMINI_MODEL,
    "groq": "openai/gpt-oss-120b",
    "mistral": "mistral-large-latest",
    "openrouter": "z-ai/glm-5.3:free",
    "nvidia": "nvidia/llama-3.3-nemotron-super-49b-v1",
}

# Обратная совместимость для импортов
RECOMMENDED_GEMINI_MODELS = SERVICE_RECOMMENDED_MODELS["gemini"]
ALLOWED_GEMINI_CLI_MODELS = set(RECOMMENDED_GEMINI_MODELS)

DEPRECATED_MODEL_MIGRATIONS = {
    "gemini-4-hydrogen": "gemini-3.8-flash",
    "gemini-3.6-flash": "gemini-3.5-flash-lite",
    "gemini-2.5-flash": "gemini-3.5-flash-lite",
    "gemini-2.5-flash-lite": "gemini-3.5-flash-lite",
    "gemini-2.5-pro": "gemini-3.8-flash",
}

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
GEMINI_RATE_LIMIT_URL = "https://aistudio.google.com/rate-limit"

_PROXY_RE = re.compile(r"^(?:https?|socks5h?)://[a-zA-Z0-9._:@\-\[\]]+(?::\d{1,5})?/?$")
_MODEL_ID_RE = re.compile(r"^gemini-[a-zA-Z0-9._-]{2,72}$")
_GENERIC_MODEL_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._:/-]{1,120}$")
_NON_TEXT_MODEL_RE = re.compile(
    r"(?:tts|live|transcribe|image|embedding|embed|aqa|vision|banana|omni|robotics|computer-use|deep-research|customtools|veo|imagen|learnlm|audio|dialog|thinking-exp|whisper|guard|playai|orpheus|moderation|ocr|voxtral|rerank|parse|parakeet|riva|diffusion|flux|cosmos|vila|neva)",
    re.IGNORECASE,
)
_MODEL_VERSION_RE = re.compile(r"^gemini-(\d+)(?:\.(\d+))?(?:-|$)", re.IGNORECASE)
_SNAPSHOT_SUFFIX_RE = re.compile(r"(?:-\d{3}|-\d{2}-\d{4}|-\d{4}|-latest|-exp(?:-[a-z0-9-]+)?)$", re.IGNORECASE)
_LIKELY_PAID_NAME_RE = re.compile(r"(?:^|-)(?:pro|ultra|max|neon|carbon|cobalt|platinum)(?:-|$)", re.IGNORECASE)
_MIN_CURRENT_MAJOR_VERSION = 3
_RETRY_DELAY_RE = re.compile(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"')


def get_service_meta(service: str | None) -> dict[str, Any]:
    svc = (service or DEFAULT_API_SERVICE).strip().lower()
    return SUPPORTED_API_SERVICE_MAP.get(svc, SUPPORTED_API_SERVICE_MAP[DEFAULT_API_SERVICE])


def validate_service_id(service: str) -> str:
    clean = (service or "").strip().lower()
    if clean not in SUPPORTED_API_SERVICE_IDS:
        raise ValueError(f"Неподдерживаемый API-сервис: {clean}")
    return clean


def _pacific_today_str() -> str:
    if ZoneInfo is not None:
        try:
            return datetime.now(ZoneInfo("America/Los_Angeles")).strftime("%Y-%m-%d")
        except Exception:
            pass
    return datetime.now(timezone(timedelta(hours=-8))).strftime("%Y-%m-%d")


def format_short_gemini_name(model_id: str) -> str:
    meta = GEMINI_MODEL_META.get(model_id)
    if meta and meta.get("short"):
        return meta["short"]
    raw = str(model_id or "").strip()
    if raw.lower().startswith("gemini-"):
        short = re.sub(r"^gemini-", "G-", raw, flags=re.IGNORECASE)
        short = short.replace("-flash-lite", " Lite").replace("-flash", " Flash").replace("-preview", "")
        return short[:16] or "Gemini"
    # OpenAI-compatible provider/model:free -> compact label
    short = raw.split("/")[-1]
    short = re.sub(r":free$", "", short, flags=re.IGNORECASE)
    short = short.replace("-instruct", "").replace("-versatile", "").replace("-latest", "")
    return short[:16] or "API"


def validate_proxy_url(proxy: str) -> str:
    clean = (proxy or "").strip()
    if not clean:
        return ""
    if len(clean) > 200 or any(c in clean for c in ("\n", "\r", " ", "\t", ";", "&", "|", "`", "$")):
        raise ValueError("Некорректный URL прокси.")
    if not _PROXY_RE.match(clean):
        raise ValueError("Прокси должен быть в формате http://, https:// или socks5://host:port.")
    return clean


def validate_model_id(model: str, service: str = "gemini") -> str:
    svc = (service or DEFAULT_API_SERVICE).strip().lower()
    clean = (model or "").strip()
    if svc == "gemini":
        if clean.startswith("models/"):
            clean = clean[len("models/"):]
        if clean in DEPRECATED_MODEL_MIGRATIONS:
            clean = DEPRECATED_MODEL_MIGRATIONS[clean]
        if not _MODEL_ID_RE.match(clean):
            raise ValueError(f"Некорректный идентификатор модели Gemini: {clean}")
        return clean
    if not _GENERIC_MODEL_ID_RE.match(clean):
        raise ValueError(f"Некорректный идентификатор модели для {get_service_meta(svc)['name']}: {clean}")
    return clean


def validate_api_key(key: str, service: str = "gemini") -> str:
    _ = service
    clean = (key or "").strip()
    if not clean:
        raise ValueError("API-ключ не может быть пустым.")
    if len(clean) < 12 or len(clean) > 256:
        raise ValueError("Некорректная длина API-ключа.")
    if any(ord(c) < 33 or ord(c) > 126 for c in clean):
        raise ValueError("API-ключ содержит недопустимые символы или пробелы.")
    return clean


def mask_api_key(key: str) -> str:
    clean = (key or "").strip()
    if not clean:
        return ""
    if len(clean) >= 10:
        return f"{clean[:4]}••••{clean[-4:]}"
    return "••••"


def _sanitize_error_text(text: str, api_key: str) -> str:
    cleaned = str(text or "").strip()
    if api_key and api_key in cleaned:
        cleaned = cleaned.replace(api_key, "[REDACTED]")
    return cleaned[:260]


def _parse_retry_after_seconds(headers: Any, body_text: str) -> int:
    try:
        ra = headers.get("retry-after") if headers else None
        if ra:
            val = int(float(str(ra).strip()))
            if 1 <= val <= 3600:
                return val
    except Exception:
        pass
    m = _RETRY_DELAY_RE.search(body_text or "")
    if m:
        try:
            val = int(float(m.group(1)))
            if 1 <= val <= 3600:
                return val
        except ValueError:
            pass
    return 30


def _build_httpx_client(timeout: float, proxy: str) -> httpx.AsyncClient:
    kwargs: dict[str, Any] = {
        "timeout": httpx.Timeout(timeout, connect=15.0),
    }
    if proxy:
        try:
            try:
                return httpx.AsyncClient(proxy=proxy, **kwargs)
            except TypeError:
                return httpx.AsyncClient(proxies=proxy, **kwargs)
        except ImportError as exc:
            if proxy.lower().startswith("socks"):
                raise RuntimeError(
                    "Для SOCKS5-прокси установите пакет socksio: pip install socksio"
                ) from exc
            raise
    return httpx.AsyncClient(**kwargs)


def _messages_to_gemini_payload(
    messages: list[dict[str, Any]],
    *,
    temperature: float = 0.4,
    max_tokens: int = 2048,
    top_p: float = 0.9,
) -> dict[str, Any]:
    _ = (temperature, top_p)
    system_parts: list[dict[str, str]] = []
    contents: list[dict[str, Any]] = []

    for m in messages or []:
        role = str(m.get("role") or "user").strip().lower()
        content = str(m.get("content") or "").strip()
        atts = m.get("attachments") if isinstance(m.get("attachments"), list) else []
        if not content and not atts:
            continue
        if role == "system":
            if content:
                system_parts.append({"text": content})
            continue
        gem_role = "model" if role == "assistant" else "user"
        msg_parts: list[dict[str, Any]] = []
        for att in atts:
            if not isinstance(att, dict):
                continue
            mime = str(att.get("mime_type") or "").strip()
            b64 = str(att.get("data_base64") or "").strip()
            if mime and b64:
                msg_parts.append({"inline_data": {"mime_type": mime, "data": b64}})
        if content:
            msg_parts.append({"text": content})
        if not msg_parts:
            continue
        if contents and contents[-1]["role"] == gem_role:
            contents[-1]["parts"].extend(msg_parts)
        else:
            contents.append({"role": gem_role, "parts": msg_parts})

    if not contents:
        if system_parts:
            contents = [{"role": "user", "parts": system_parts}]
            system_parts = []
        else:
            contents = [{"role": "user", "parts": [{"text": "OK"}]}]

    if contents[-1]["role"] == "model":
        contents.append({"role": "user", "parts": [{"text": "Продолжи."}]})

    payload: dict[str, Any] = {
        "contents": contents,
        "generationConfig": {
            "maxOutputTokens": max(8, min(8192, int(max_tokens))),
        },
    }
    if system_parts:
        payload["systemInstruction"] = {"parts": system_parts}
    return payload


def _messages_to_openai_payload(
    messages: list[dict[str, Any]],
    *,
    model: str,
    temperature: float = 0.4,
    max_tokens: int = 2048,
    top_p: float = 0.9,
    stream: bool = False,
) -> dict[str, Any]:
    oai_msgs: list[dict[str, Any]] = []
    for m in messages or []:
        role = str(m.get("role") or "user").strip().lower()
        if role not in ("system", "user", "assistant"):
            role = "user"
        content = str(m.get("content") or "").strip()
        atts = m.get("attachments") if isinstance(m.get("attachments"), list) else []
        img_atts = [
            a for a in atts
            if isinstance(a, dict)
            and str(a.get("mime_type") or "").startswith("image/")
            and str(a.get("data_base64") or "").strip()
        ]
        if not content and not img_atts:
            continue
        if img_atts and role == "user":
            blocks: list[dict[str, Any]] = []
            if content:
                blocks.append({"type": "text", "text": content})
            for a in img_atts:
                blocks.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:{a['mime_type']};base64,{a['data_base64']}"},
                })
            oai_msgs.append({"role": role, "content": blocks})
        else:
            oai_msgs.append({"role": role, "content": content})

    if not oai_msgs:
        oai_msgs = [{"role": "user", "content": "OK"}]
    elif oai_msgs[-1]["role"] == "assistant":
        oai_msgs.append({"role": "user", "content": "Продолжи."})

    return {
        "model": model,
        "messages": oai_msgs,
        "temperature": max(0.0, min(2.0, float(temperature))),
        "top_p": max(0.05, min(1.0, float(top_p))),
        "max_tokens": max(8, min(8192, int(max_tokens))),
        "stream": bool(stream),
    }


def _extract_gemini_text(data: dict[str, Any]) -> str:
    candidates = data.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        return ""
    first = candidates[0] if isinstance(candidates[0], dict) else {}
    content = first.get("content") if isinstance(first.get("content"), dict) else {}
    parts = content.get("parts") if isinstance(content.get("parts"), list) else []
    out_chunks: list[str] = []
    for part in parts:
        if not isinstance(part, dict):
            continue
        if part.get("thought") is True:
            continue
        txt = part.get("text")
        if isinstance(txt, str) and txt:
            out_chunks.append(txt)
    return "".join(out_chunks).strip()


def _extract_gemini_stream_delta(data: dict[str, Any]) -> str:
    """Извлекает дельту текста из SSE-чанка Gemini БЕЗ .strip(), чтобы не терять пробелы на стыках токенов."""
    candidates = data.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        return ""
    first = candidates[0] if isinstance(candidates[0], dict) else {}
    content = first.get("content") if isinstance(first.get("content"), dict) else {}
    parts = content.get("parts") if isinstance(content.get("parts"), list) else []
    out_chunks: list[str] = []
    for part in parts:
        if not isinstance(part, dict):
            continue
        if part.get("thought") is True:
            continue
        txt = part.get("text")
        if isinstance(txt, str) and txt:
            out_chunks.append(txt)
    return "".join(out_chunks)


def _extract_openai_text(data: dict[str, Any]) -> str:
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""
    first = choices[0] if isinstance(choices[0], dict) else {}
    msg = first.get("message") if isinstance(first.get("message"), dict) else {}
    content = msg.get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        chunks = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                chunks.append(item["text"])
        return "".join(chunks).strip()
    return ""


def _extract_openai_stream_delta(chunk: dict[str, Any]) -> str:
    choices = chunk.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""
    first = choices[0] if isinstance(choices[0], dict) else {}
    delta = first.get("delta") if isinstance(first.get("delta"), dict) else {}
    content = delta.get("content")
    return content if isinstance(content, str) else ""


def _extract_usage_tokens(data: dict[str, Any]) -> tuple[int, int, int]:
    meta = data.get("usageMetadata") if isinstance(data, dict) else None
    if isinstance(meta, dict):
        prompt_t = int(meta.get("promptTokenCount") or 0)
        cand_t = int(meta.get("candidatesTokenCount") or 0)
        total_t = int(meta.get("totalTokenCount") or (prompt_t + cand_t))
        return max(0, prompt_t), max(0, cand_t), max(0, total_t)
    usage = data.get("usage") if isinstance(data, dict) else None
    if isinstance(usage, dict):
        prompt_t = int(usage.get("prompt_tokens") or 0)
        cand_t = int(usage.get("completion_tokens") or 0)
        total_t = int(usage.get("total_tokens") or (prompt_t + cand_t))
        return max(0, prompt_t), max(0, cand_t), max(0, total_t)
    return 0, 0, 0


def _format_api_http_error(status_code: int, body_text: str, api_key: str, service: str = "gemini") -> str:
    svc_meta = get_service_meta(service)
    svc_name = svc_meta["name"]
    raw_msg = ""
    try:
        parsed = json.loads(body_text)
        if isinstance(parsed, dict):
            if isinstance(parsed.get("error"), dict):
                raw_msg = str(parsed["error"].get("message") or "")
            elif isinstance(parsed.get("message"), str):
                raw_msg = parsed["message"]
            elif isinstance(parsed.get("detail"), str):
                raw_msg = parsed["detail"]
    except Exception:
        raw_msg = body_text or ""

    low = raw_msg.lower()
    if "location is not supported" in low or "region" in low and "not supported" in low:
        return f"{svc_name} недоступен напрямую из вашего региона. Укажите HTTP/HTTPS или SOCKS5 прокси (VPN)."
    if "api_key_invalid" in low or "api key not valid" in low or "invalid api key" in low or "invalid_api_key" in low or status_code == 401:
        return f"Неверный API-ключ для {svc_name} (401). Проверьте ключ во вкладке «Секреты»."
    if status_code == 402 or "insufficient" in low and "credit" in low:
        return f"Закончились бесплатные кредиты {svc_name} (402)."
    if status_code == 404 or "no longer available" in low or "not found" in low or "model_not_found" in low:
        return f"Выбранная модель {svc_name} устарела или недоступна для этого ключа (404)."
    if status_code == 429 or "quota" in low or "resource_exhausted" in low or "rate limit" in low or "rate_limit" in low:
        return f"Превышен лимит бесплатной квоты {svc_name} (429)."
    if status_code == 503 or "high demand" in low or "overloaded" in low:
        return f"Модель {svc_name} временно перегружена на стороне провайдера (503)."
    if status_code == 403:
        return f"Доступ к {svc_name} отклонён (403). Проверьте ключ и регион/прокси."
    detail = _sanitize_error_text(raw_msg or f"HTTP {status_code}", api_key)
    return f"Ошибка {svc_name} ({status_code}): {detail}"


class GeminiCLIManager:
    """
    Управляет прямым HTTPS-подключением к Google Gemini API для гибридного режима (без CLI и Node.js):
    - Поддерживает два режима:
      1) auto_switch=True — автоматическое понижение и повышение модели от самой сильной
         (gemini-3.8-flash → 3.5-flash-lite → 3.1-flash-lite)
         вплоть до временного отката на локальную модель и возврата назад при освобождении.
      2) auto_switch=False — ручной выбор конкретной модели пользователем с показом доступности каждой.
    - Ведёт реальный учёт статуса доступности и расхода по каждой модели.
    """

    def __init__(self, config_path: Path) -> None:
        self.config_path = config_path
        self.server_keys_path = config_path.parent / "server_api_keys.json"
        self.secret_path = config_path.parent / "gemini_api_key.secret"
        self.usage_path = config_path.parent / "api_usage_stats.json"
        self._legacy_usage_path = config_path.parent / "gemini_usage_stats.json"
        self.api_service: str = DEFAULT_API_SERVICE
        self.enabled: bool = True
        self.auto_switch: bool = True
        self.model: str = DEFAULT_GEMINI_MODEL
        self.proxy: str = ""
        self.timeout_seconds: int = 45
        self._scope_state: dict[str, dict[str, Any]] = {}
        self._recent_probe_contexts: dict[str, tuple[float, dict[str, Any] | None]] = {}
        self._usage_date_pt: str = _pacific_today_str()
        self._usage_by_model: dict[str, dict[str, Any]] = {}
        self._recent_events: dict[str, list[tuple[float, int]]] = {}
        self._model_health: dict[str, dict[str, Any]] = {}
        self._probe_locks: dict[str, asyncio.Lock] = {}
        self._wake_event: asyncio.Event | None = None
        self._load_config()
        self._load_usage()

    def _build_scope_key(
        self,
        service: str | None = None,
        api_key: str | None = None,
    ) -> str:
        svc = (service or self.effective_api_service()).strip().lower()
        if api_key is None:
            api_key, _ = self._get_api_key_and_source()
        clean_key = (api_key or "").strip()
        if clean_key:
            fp = hashlib.sha256(clean_key.encode("utf-8")).hexdigest()[:12]
            return f"{svc}:key:{fp}"
        mode = self.effective_api_mode()
        uid = str((self._user_ctx() or {}).get("user_id") or "global")
        return f"{svc}:nokey:{mode}:{uid}"

    def _scoped_model_key(
        self,
        model_id: str,
        *,
        service: str | None = None,
        api_key: str | None = None,
    ) -> str:
        svc = (service or self.effective_api_service()).strip().lower()
        canonical_model = str(model_id or "").strip()
        try:
            canonical_model = validate_model_id(canonical_model, service=svc)
        except ValueError:
            pass
        return f"{self._build_scope_key(svc, api_key)}::{canonical_model}"

    def _get_scope_state(self, scope_key: str | None = None) -> dict[str, Any]:
        key = scope_key or self._build_scope_key()
        st = self._scope_state.get(key)
        if st is None:
            st = {
                "runtime_engine": "gemini" if self.effective_enabled() else "local",
                "last_error": "",
                "last_used_model": "",
                "success_count": 0,
                "fallback_count": 0,
                "last_full_probe_ts": 0.0,
                "last_activity_ts": 0.0,
            }
            self._scope_state[key] = st
        return st

    def _get_probe_lock(self, scope_key: str) -> asyncio.Lock:
        lock = self._probe_locks.get(scope_key)
        if lock is None:
            lock = asyncio.Lock()
            self._probe_locks[scope_key] = lock
        return lock

    def _remember_probe_context(self, scope_key: str) -> None:
        now = time.time()
        cur_ctx = self._user_ctx()
        self._recent_probe_contexts[scope_key] = (
            now,
            dict(cur_ctx) if isinstance(cur_ctx, dict) else None,
        )
        # Очищаем неактивные записи старше 10 минут
        cutoff = now - 600.0
        for k in [sk for sk, (ts, _) in self._recent_probe_contexts.items() if ts < cutoff]:
            self._recent_probe_contexts.pop(k, None)

    @property
    def runtime_engine(self) -> str:
        return str(self._get_scope_state()["runtime_engine"])

    @runtime_engine.setter
    def runtime_engine(self, value: str) -> None:
        self._get_scope_state()["runtime_engine"] = str(value)

    @property
    def last_error(self) -> str:
        return str(self._get_scope_state()["last_error"])

    @last_error.setter
    def last_error(self, value: str) -> None:
        self._get_scope_state()["last_error"] = str(value)

    @property
    def last_used_model(self) -> str:
        return str(self._get_scope_state()["last_used_model"])

    @last_used_model.setter
    def last_used_model(self, value: str) -> None:
        self._get_scope_state()["last_used_model"] = str(value)

    @property
    def success_count(self) -> int:
        return int(self._get_scope_state()["success_count"])

    @success_count.setter
    def success_count(self, value: int) -> None:
        self._get_scope_state()["success_count"] = int(value)

    @property
    def fallback_count(self) -> int:
        return int(self._get_scope_state()["fallback_count"])

    @fallback_count.setter
    def fallback_count(self, value: int) -> None:
        self._get_scope_state()["fallback_count"] = int(value)

    @property
    def last_activity_ts(self) -> float:
        return float(self._get_scope_state()["last_activity_ts"])

    @last_activity_ts.setter
    def last_activity_ts(self, value: float) -> None:
        self._get_scope_state()["last_activity_ts"] = float(value)

    def _load_config(self) -> None:
        if not self.config_path.exists():
            return
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return
            raw_svc = str(data.get("api_service") or DEFAULT_API_SERVICE).strip().lower()
            self.api_service = raw_svc if raw_svc in SUPPORTED_API_SERVICE_IDS else DEFAULT_API_SERVICE
            self.enabled = bool(data.get("enabled", False))
            self.auto_switch = bool(data.get("auto_switch", True))
            default_mdl = SERVICE_DEFAULT_MODEL.get(self.api_service, DEFAULT_GEMINI_MODEL)
            raw_mdl = str(data.get("model") or default_mdl).strip()
            migrated = raw_mdl in DEPRECATED_MODEL_MIGRATIONS
            try:
                self.model = validate_model_id(raw_mdl, service=self.api_service)
            except ValueError:
                self.model = default_mdl
                migrated = True
            try:
                self.proxy = validate_proxy_url(str(data.get("proxy") or ""))
            except ValueError:
                self.proxy = ""
            try:
                self.timeout_seconds = max(15, min(180, int(data.get("timeout_seconds", 45))))
            except (TypeError, ValueError):
                self.timeout_seconds = 45
            if migrated:
                self._save_config()
        except Exception:
            pass

    def _save_config(self) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "api_service": self.api_service,
            "enabled": self.enabled,
            "auto_switch": self.auto_switch,
            "model": self.model,
            "proxy": self.proxy,
            "timeout_seconds": self.timeout_seconds,
        }
        self.config_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.chmod(self.config_path, 0o600)
        except OSError:
            pass

    def _ensure_usage_date(self) -> None:
        today = _pacific_today_str()
        if today != self._usage_date_pt:
            self._usage_date_pt = today
            self._usage_by_model = {}
            self._recent_events = {}
            self._save_usage()

    def _load_usage(self) -> None:
        today = _pacific_today_str()
        self._usage_date_pt = today
        if not self.usage_path.exists() and self._legacy_usage_path.exists():
            try:
                self._legacy_usage_path.replace(self.usage_path)
            except OSError:
                pass
        if not self.usage_path.exists():
            return
        try:
            raw = json.loads(self.usage_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and raw.get("date_pt") == today and isinstance(raw.get("models"), dict):
                # Оставляем только скоупированные записи (формат v2: "<scope>::<model_id>"),
                # старые глобальные ключи безопасно игнорируем при обновлении.
                self._usage_by_model = {
                    k: v
                    for k, v in raw["models"].items()
                    if isinstance(k, str) and "::" in k and isinstance(v, dict)
                }
        except Exception:
            self._usage_by_model = {}

    def _save_usage(self) -> None:
        try:
            self.usage_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "schema": 2,
                "date_pt": self._usage_date_pt,
                "models": self._usage_by_model,
            }
            self.usage_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            try:
                os.chmod(self.usage_path, 0o600)
            except OSError:
                pass
        except OSError:
            pass

    def _set_model_health(
        self,
        model_id: str,
        *,
        status: str,
        status_code: int = 200,
        latency_ms: int = 0,
        message: str = "",
        service: str | None = None,
        api_key: str | None = None,
    ) -> None:
        skey = self._scoped_model_key(model_id, service=service, api_key=api_key)
        self._model_health[skey] = {
            "status": status,  # "ok" | "busy" | "error" | "unknown"
            "status_code": status_code,
            "latency_ms": int(latency_ms),
            "message": message[:160],
            "checked_at": time.time(),
        }

    def get_model_health(
        self,
        model_id: str,
        *,
        service: str | None = None,
        api_key: str | None = None,
    ) -> dict[str, Any]:
        now = time.time()
        skey = self._scoped_model_key(model_id, service=service, api_key=api_key)
        entry = self._usage_by_model.get(skey) or {}
        limited_until = float(entry.get("rate_limited_until", 0.0) or 0.0)
        cooldown = max(0, int(round(limited_until - now))) if limited_until > now else 0
        h = self._model_health.get(skey) or {}
        st = str(h.get("status") or "unknown")
        code = int(h.get("status_code") or 0)
        lat = int(h.get("latency_ms") or 0)
        checked_at = float(h.get("checked_at") or 0.0)

        checked_ago = int(max(0.0, now - checked_at)) if checked_at > 0 else None

        if cooldown > 0:
            if code == 429:
                lbl = f"Лимит 429 ({cooldown} с)"
            elif code == 504:
                lbl = f"Таймаут 504 ({cooldown} с)"
            elif code in (400, 404):
                lbl = f"Недоступна {code} ({cooldown} с)"
            else:
                lbl = f"Перегружена {code or 503} ({cooldown} с)"
            return {
                "status": "busy",
                "label": lbl,
                "status_code": code or 503,
                "latency_ms": lat,
                "cooldown_seconds": cooldown,
                "checked_at": checked_at,
                "checked_ago_seconds": checked_ago,
            }
        if st == "busy":
            if code == 429:
                lbl = "Лимит 429"
            elif code == 504:
                lbl = "Таймаут 504"
            else:
                lbl = f"Перегружена {code or 503}"
            return {
                "status": "busy",
                "label": lbl,
                "status_code": code or 503,
                "latency_ms": lat,
                "cooldown_seconds": 0,
                "checked_at": checked_at,
                "checked_ago_seconds": checked_ago,
            }
        if st == "ok":
            return {
                "status": "ok",
                "label": f"Доступна · {lat} мс" if lat > 0 else "Доступна",
                "status_code": 200,
                "latency_ms": lat,
                "cooldown_seconds": 0,
                "checked_at": checked_at,
                "checked_ago_seconds": checked_ago,
            }
        if st == "error":
            return {
                "status": "error",
                "label": f"Недоступна ({code})" if code else "Недоступна",
                "status_code": code,
                "latency_ms": lat,
                "cooldown_seconds": 0,
                "checked_at": checked_at,
                "checked_ago_seconds": checked_ago,
            }
        return {
            "status": "unknown",
            "label": "Ожидает пинга",
            "status_code": 0,
            "latency_ms": 0,
            "cooldown_seconds": 0,
            "checked_at": 0.0,
            "checked_ago_seconds": None,
        }

    def _record_usage_success(
        self,
        model_id: str,
        *,
        prompt_tokens: int,
        output_tokens: int,
        total_tokens: int,
        latency_ms: int,
        service: str | None = None,
        api_key: str | None = None,
    ) -> None:
        self._ensure_usage_date()
        now = time.time()
        skey = self._scoped_model_key(model_id, service=service, api_key=api_key)
        entry = self._usage_by_model.setdefault(
            skey,
            {
                "requests_today": 0,
                "input_tokens_today": 0,
                "output_tokens_today": 0,
                "total_tokens_today": 0,
                "rate_limit_hits_today": 0,
                "rate_limited_until": 0.0,
                "last_latency_ms": 0,
            },
        )
        entry["requests_today"] = int(entry.get("requests_today", 0)) + 1
        entry["input_tokens_today"] = int(entry.get("input_tokens_today", 0)) + prompt_tokens
        entry["output_tokens_today"] = int(entry.get("output_tokens_today", 0)) + output_tokens
        entry["total_tokens_today"] = int(entry.get("total_tokens_today", 0)) + total_tokens
        entry["last_latency_ms"] = int(latency_ms)
        entry["rate_limited_until"] = 0.0

        ev = self._recent_events.setdefault(skey, [])
        ev.append((now, total_tokens))
        cutoff = now - 60.0
        self._recent_events[skey] = [(ts, tok) for ts, tok in ev if ts >= cutoff]
        self._set_model_health(
            model_id,
            status="ok",
            status_code=200,
            latency_ms=latency_ms,
            service=service,
            api_key=api_key,
        )
        self._save_usage()

    def _record_rate_limit(
        self,
        model_id: str,
        retry_after_sec: int,
        *,
        status_code: int = 429,
        service: str | None = None,
        api_key: str | None = None,
    ) -> None:
        self._ensure_usage_date()
        now = time.time()
        skey = self._scoped_model_key(model_id, service=service, api_key=api_key)
        entry = self._usage_by_model.setdefault(
            skey,
            {
                "requests_today": 0,
                "input_tokens_today": 0,
                "output_tokens_today": 0,
                "total_tokens_today": 0,
                "rate_limit_hits_today": 0,
                "rate_limited_until": 0.0,
                "last_latency_ms": 0,
            },
        )
        if status_code == 429:
            entry["rate_limit_hits_today"] = int(entry.get("rate_limit_hits_today", 0)) + 1
        entry["rate_limited_until"] = now + max(5, int(retry_after_sec))
        self._set_model_health(
            model_id,
            status="busy",
            status_code=status_code,
            service=service,
            api_key=api_key,
        )
        self._save_usage()

    def get_model_usage(
        self,
        model_id: str | None = None,
        *,
        service: str | None = None,
        api_key: str | None = None,
    ) -> dict[str, Any]:
        self._ensure_usage_date()
        target = model_id or self.effective_model()
        skey = self._scoped_model_key(target, service=service, api_key=api_key)
        now = time.time()
        cutoff = now - 60.0
        recent = [(ts, tok) for ts, tok in self._recent_events.get(skey, []) if ts >= cutoff]
        self._recent_events[skey] = recent
        rpm_used = len(recent)
        tpm_used = sum(tok for _, tok in recent)

        entry = self._usage_by_model.get(skey) or {}
        health = self.get_model_health(target, service=service, api_key=api_key)
        meta = GEMINI_MODEL_META.get(target, {})

        return {
            "model": target,
            "short_name": format_short_gemini_name(target),
            "rpm_used": rpm_used,
            "tpm_used": tpm_used,
            "rpd_used": int(entry.get("requests_today", 0) or 0),
            "input_tokens_today": int(entry.get("input_tokens_today", 0) or 0),
            "output_tokens_today": int(entry.get("output_tokens_today", 0) or 0),
            "total_tokens_today": int(entry.get("total_tokens_today", 0) or 0),
            "rate_limit_hits_today": int(entry.get("rate_limit_hits_today", 0) or 0),
            "cooldown_seconds": health["cooldown_seconds"],
            "health_status": health["status"],
            "health_label": health["label"],
            "checked_at": health["checked_at"],
            "checked_ago_seconds": health["checked_ago_seconds"],
            "last_latency_ms": int(entry.get("last_latency_ms", 0) or health["latency_ms"] or 0),
            "reset_date_pt": self._usage_date_pt,
            "tier": meta.get("tier", "unknown"),
            "context_window": meta.get("context", "1M"),
            "max_output": meta.get("max_output", "64K"),
            "hint": meta.get("hint", ""),
            "rate_limit_url": get_service_meta(self.effective_api_service())["rate_limit_url"],
        }

    def _user_ctx(self) -> dict[str, Any] | None:
        return active_gemini_user_ctx.get()

    def effective_api_service(self) -> str:
        ctx = self._user_ctx()
        if ctx:
            svc = str(ctx.get("api_service") or "").strip().lower()
            if svc in SUPPORTED_API_SERVICE_IDS:
                return svc
        return self.api_service if self.api_service in SUPPORTED_API_SERVICE_IDS else DEFAULT_API_SERVICE

    def _recommended_models(self, service: str | None = None) -> list[str]:
        svc = (service or self.effective_api_service()).strip().lower()
        return list(SERVICE_RECOMMENDED_MODELS.get(svc, SERVICE_RECOMMENDED_MODELS[DEFAULT_API_SERVICE]))

    def _default_model_for_service(self, service: str | None = None) -> str:
        svc = (service or self.effective_api_service()).strip().lower()
        return SERVICE_DEFAULT_MODEL.get(svc, DEFAULT_GEMINI_MODEL)

    def _get_last_used_for_service(
        self,
        service: str | None = None,
        *,
        api_key: str | None = None,
    ) -> str:
        scope_key = self._build_scope_key(service, api_key)
        return str(self._get_scope_state(scope_key)["last_used_model"])

    def _set_last_used_for_service(
        self,
        service: str,
        model_id: str,
        *,
        api_key: str | None = None,
    ) -> None:
        scope_key = self._build_scope_key(service, api_key)
        self._get_scope_state(scope_key)["last_used_model"] = model_id

    def effective_api_mode(self) -> str:
        ctx = self._user_ctx()
        if ctx:
            mode = str(ctx.get("api_mode") or "server").strip().lower()
            if mode in ("server", "personal"):
                return mode
        return "server"

    def effective_enabled(self) -> bool:
        ctx = self._user_ctx()
        if ctx is not None and "enabled" in ctx:
            return bool(ctx["enabled"])
        return bool(self.enabled)

    def effective_auto_switch(self) -> bool:
        ctx = self._user_ctx()
        if ctx is not None and "auto_switch" in ctx:
            return bool(ctx["auto_switch"])
        return bool(self.auto_switch)

    def _model_belongs_to_service(self, model_id: str, service: str) -> bool:
        if not model_id:
            return False
        if service == "gemini":
            return bool(_MODEL_ID_RE.match(model_id))
        if _MODEL_ID_RE.match(model_id):
            return False
        if service == "openrouter":
            return model_id.endswith(":free") or model_id == "openrouter/free" or "/" in model_id
        return bool(_GENERIC_MODEL_ID_RE.match(model_id))

    def effective_model(self) -> str:
        svc = self.effective_api_service()
        ctx = self._user_ctx()
        if ctx:
            raw_m = str(ctx.get("model") or "").strip()
            if raw_m:
                try:
                    val = validate_model_id(raw_m, service=svc)
                    if self._model_belongs_to_service(val, svc):
                        return val
                except ValueError:
                    pass
        if self._model_belongs_to_service(self.model, svc):
            return self.model
        return self._default_model_for_service(svc)

    def _read_server_keys_file(self) -> dict[str, Any]:
        if not self.server_keys_path.exists():
            return {}
        try:
            data = json.loads(self.server_keys_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _get_server_api_key_and_source(self, service: str | None = None) -> tuple[str, str]:
        svc = (service or self.effective_api_service()).strip().lower()
        meta = get_service_meta(svc)
        for env_name in meta.get("env_vars") or []:
            env_key = (os.getenv(env_name) or "").strip()
            if env_key:
                return env_key, "env"
        srv_data = self._read_server_keys_file()
        svc_entry = srv_data.get(svc)
        if isinstance(svc_entry, str) and svc_entry.strip():
            return svc_entry.strip(), "server_file"
        if isinstance(svc_entry, dict):
            file_key = str(svc_entry.get("api_key") or "").strip()
            if file_key:
                return file_key, "server_file"
        if svc == "gemini" and self.secret_path.exists():
            try:
                raw = self.secret_path.read_text(encoding="utf-8").strip()
                if raw:
                    return raw, "legacy_secret"
            except OSError:
                pass
        return "", ""

    def _get_server_proxy(self, service: str | None = None) -> str:
        svc = (service or self.effective_api_service()).strip().lower()
        meta = get_service_meta(svc)
        for env_name in meta.get("proxy_env_vars") or []:
            env_p = (os.getenv(env_name) or "").strip()
            if env_p:
                try:
                    return validate_proxy_url(env_p)
                except ValueError:
                    pass
        srv_data = self._read_server_keys_file()
        svc_entry = srv_data.get(svc)
        if isinstance(svc_entry, dict):
            file_p = str(svc_entry.get("proxy") or "").strip()
            if file_p:
                try:
                    return validate_proxy_url(file_p)
                except ValueError:
                    pass
        return self.proxy

    def set_server_proxy(self, service: str, proxy: str) -> str:
        svc = validate_service_id(service)
        clean_p = validate_proxy_url(proxy)
        data = self._read_server_keys_file()
        entry = data.get(svc)
        if isinstance(entry, str):
            entry = {"api_key": entry.strip(), "proxy": clean_p}
        elif isinstance(entry, dict):
            entry = dict(entry)
            entry["proxy"] = clean_p
        else:
            entry = {"api_key": "", "proxy": clean_p}
        data[svc] = entry
        self.server_keys_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.server_keys_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp_path.replace(self.server_keys_path)
        if svc == "gemini" and not clean_p:
            self.proxy = ""
        # Сбрасываем сетевые кулдауны, чтобы модели сразу ожили после смены/очистки прокси
        server_key, _ = self._get_server_api_key_and_source(svc)
        scope_prefix = self._build_scope_key(svc, server_key) + "::"
        for skey, info in list(self._usage_by_model.items()):
            if skey.startswith(scope_prefix) and isinstance(info, dict):
                info["rate_limited_until"] = 0.0
                info["last_error"] = ""
        for skey, info in list(self._model_health.items()):
            if skey.startswith(scope_prefix) and isinstance(info, dict) and info.get("status") == "busy":
                info["status"] = "unknown"
                info["status_code"] = 0
                info["message"] = ""
        self.last_error = ""
        return clean_p

    def effective_proxy(self) -> str:
        if self.effective_api_mode() == "personal":
            ctx = self._user_ctx() or {}
            raw_p = str(ctx.get("personal_proxy") or "").strip()
            if raw_p:
                try:
                    return validate_proxy_url(raw_p)
                except ValueError:
                    return ""
            return ""
        return self._get_server_proxy(self.effective_api_service())

    def _get_api_key_and_source(self) -> tuple[str, str]:
        if self.effective_api_mode() == "personal":
            ctx = self._user_ctx() or {}
            p_key = str(ctx.get("personal_api_key") or "").strip()
            if p_key:
                return p_key, "personal_secret"
            return "", ""
        return self._get_server_api_key_and_source(self.effective_api_service())

    def has_api_key(self) -> bool:
        key, _ = self._get_api_key_and_source()
        return bool(key)

    def _save_api_key(self, api_key: str) -> None:
        clean = validate_api_key(api_key)
        self.secret_path.parent.mkdir(parents=True, exist_ok=True)
        self.secret_path.write_text(clean, encoding="utf-8")
        try:
            os.chmod(self.secret_path, 0o600)
        except OSError:
            pass

    def _delete_saved_api_key(self) -> bool:
        if self.secret_path.exists():
            try:
                self.secret_path.unlink()
                return True
            except OSError:
                return False
        return False

    def update_settings(
        self,
        *,
        api_service: str | None = None,
        enabled: bool | None = None,
        auto_switch: bool | None = None,
        model: str | None = None,
        proxy: str | None = None,
        timeout_seconds: int | None = None,
        api_key: str | None = None,
        clear_api_key: bool | None = None,
    ) -> dict[str, Any]:
        if api_service is not None:
            self.api_service = validate_service_id(api_service)
            if model is None and not self._model_belongs_to_service(self.model, self.api_service):
                self.model = self._default_model_for_service(self.api_service)
        if auto_switch is not None:
            self.auto_switch = bool(auto_switch)
        if model is not None:
            self.model = validate_model_id(model, service=self.api_service)
            self.last_error = ""
            if not self.auto_switch:
                self.runtime_engine = "gemini"
        if proxy is not None:
            self.proxy = validate_proxy_url(proxy)
        if timeout_seconds is not None:
            self.timeout_seconds = max(15, min(180, int(timeout_seconds)))
        if clear_api_key:
            self._delete_saved_api_key()
            self.last_error = ""
        elif api_key is not None and api_key.strip():
            self._save_api_key(api_key)
            self.last_error = ""
        if enabled is not None:
            self.enabled = bool(enabled)
            if not self.enabled:
                self.last_error = ""
                self.runtime_engine = "local"
            else:
                self.runtime_engine = "gemini"
        self._save_config()
        if self.is_active() and self._wake_event is not None:
            self._wake_event.set()
        return self.get_status()

    def _pick_auto_candidate_preview(self, service: str | None = None) -> str:
        """Возвращает лучшую свободную бесплатную модель активного сервиса для отображения в режиме auto_switch."""
        if self.runtime_engine == "local":
            return "local"
        svc = (service or self.effective_api_service()).strip().lower()
        rec = self._recommended_models(svc)
        for mid in rec:
            h = self.get_model_health(mid)
            if h["status"] not in ("busy", "error"):
                return mid
        return self._get_last_used_for_service(svc) or rec[0]

    def get_status(self) -> dict[str, Any]:
        ctx = self._user_ctx() or {}
        svc = self.effective_api_service()
        svc_meta = get_service_meta(svc)
        api_mode = self.effective_api_mode()
        enabled = self.effective_enabled()
        auto_switch = self.effective_auto_switch()
        cur_model = self.effective_model()
        server_key, server_source = self._get_server_api_key_and_source(svc)
        personal_key = str(ctx.get("personal_api_key") or "").strip()
        personal_proxy = str(ctx.get("personal_proxy") or "").strip()

        key, source = self._get_api_key_and_source()
        has_key = bool(key)
        active = bool(enabled and has_key)
        allowed = self._recommended_models(svc)
        if cur_model not in allowed:
            allowed.insert(0, cur_model)

        last_m = self._get_last_used_for_service(svc)
        if not active:
            eff_model = "local"
            eff_short = "Локально"
        elif self.runtime_engine == "local":
            eff_model = "local"
            eff_short = "Локально"
        elif auto_switch:
            last_ok = bool(
                last_m
                and not self._is_model_on_cooldown(last_m)
                and self.get_model_health(last_m)["status"] not in ("busy", "error")
            )
            eff_model = last_m if last_ok else self._pick_auto_candidate_preview(svc)
            eff_short = "Локально" if eff_model == "local" else format_short_gemini_name(eff_model)
        else:
            eff_model = cur_model
            eff_short = format_short_gemini_name(cur_model)

        catalog: list[dict[str, Any]] = []
        for mid in allowed:
            u = self.get_model_usage(mid)
            catalog.append({
                "id": mid,
                "short_name": u["short_name"],
                "tier": u["tier"],
                "hint": u["hint"],
                "context_window": u["context_window"],
                "max_output": u["max_output"],
                "rpd_used": u["rpd_used"],
                "rpm_used": u["rpm_used"],
                "cooldown_seconds": u["cooldown_seconds"],
                "health_status": u["health_status"],
                "health_label": u["health_label"],
                "checked_at": u["checked_at"],
                "checked_ago_seconds": u["checked_ago_seconds"],
                "last_latency_ms": u["last_latency_ms"],
            })

        usage_target = eff_model if eff_model != "local" else cur_model
        masked_display = (
            mask_api_key(personal_key)
            if (api_mode == "personal" and personal_key)
            else ("Серверный ключ" if (api_mode == "server" and server_key) else "")
        )
        return {
            "mode": "direct_api",
            "api_service": svc,
            "api_service_name": svc_meta["name"],
            "api_service_short": svc_meta["short_name"],
            "api_service_docs_url": svc_meta["docs_url"],
            "api_service_rate_limit_url": svc_meta["rate_limit_url"],
            "api_mode": api_mode,
            "installed": True,
            "authorized": has_key,
            "has_api_key": has_key,
            "key_source": source,
            "api_key_masked": masked_display,
            "server_available": bool(server_key),
            "server_key_source": server_source,
            "personal_key_configured": bool(personal_key),
            "personal_secret_id": str(ctx.get("personal_secret_id") or ""),
            "personal_secret_label": str(ctx.get("personal_secret_label") or ""),
            "personal_proxy": personal_proxy,
            "server_proxy": self._get_server_proxy(svc),
            "supported_services": SUPPORTED_API_SERVICES,
            "enabled": enabled,
            "auto_switch": auto_switch,
            "active": active,
            "runtime_engine": self.runtime_engine if active else "local",
            "model": cur_model,
            "model_short": format_short_gemini_name(cur_model),
            "effective_model": eff_model,
            "effective_short": eff_short,
            "last_used_model": last_m or cur_model,
            "last_used_short": format_short_gemini_name(last_m or cur_model),
            "allowed_models": allowed,
            "model_catalog": catalog,
            "usage": self.get_model_usage(usage_target),
            "proxy": personal_proxy if api_mode == "personal" else self._get_server_proxy(svc),
            "timeout_seconds": self.timeout_seconds,
            "last_error": self.last_error,
            "success_count": self.success_count,
            "fallback_count": self.fallback_count,
        }

    def is_active(self) -> bool:
        return bool(self.effective_enabled() and self.has_api_key())

    def logout_google_account(self) -> dict[str, Any]:
        removed = self._delete_saved_api_key()
        self.enabled = False
        self.runtime_engine = "local"
        self.last_error = ""
        self._save_config()
        status = self.get_status()
        status["removed_credentials"] = removed
        return status

    @staticmethod
    def _parse_model_version(name: str) -> tuple[int, int]:
        m = _MODEL_VERSION_RE.match(name)
        if not m:
            return (0, 0)
        major = int(m.group(1) or 0)
        minor = int(m.group(2) or 0)
        return (major, minor)

    @staticmethod
    def _is_paid_only_model(name: str) -> bool:
        meta = GEMINI_MODEL_META.get(name)
        if meta:
            return meta.get("tier") == "paid"
        return bool(_LIKELY_PAID_NAME_RE.search(name))

    async def _detect_api_plan(
        self,
        client: httpx.AsyncClient,
        api_key: str,
        current_gen_names: list[str],
    ) -> str:
        """Определяет план текущего API-ключа Gemini ('free' или 'paid') лёгкой проверкой 1 платной модели."""
        paid_sentinels = [m for m in ("gemini-4-neon", "gemini-4-carbon") if m in current_gen_names]
        if not paid_sentinels:
            paid_sentinels = [m for m in current_gen_names if self._is_paid_only_model(m)]
        if not paid_sentinels:
            return "free"

        sentinel = paid_sentinels[0]
        url = f"{GEMINI_API_BASE}/{sentinel}:generateContent"
        headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
        payload = {
            "contents": [{"role": "user", "parts": [{"text": "1"}]}],
            "generationConfig": {"maxOutputTokens": 1, "temperature": 0.0},
        }
        try:
            resp = await client.post(url, headers=headers, json=payload, timeout=6.0)
            if resp.status_code in (200, 503):
                return "paid"
            if resp.status_code == 429:
                body_low = (resp.text or "").lower()
                if "limit: 0" in body_low or "freetier" in body_low or "free_tier" in body_low or "billing" in body_low:
                    return "free"
                return "free"
            return "free"
        except Exception:
            return "free"

    def _build_openai_headers(self, api_key: str, service: str) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }
        if service == "openrouter":
            headers["HTTP-Referer"] = "http://localhost:8000"
            headers["X-Title"] = "Lust & Love Master"
        return headers

    async def _list_openai_models_with_meta(self, service: str, api_key: str) -> dict[str, Any]:
        svc_meta = get_service_meta(service)
        url = f"{svc_meta['base_url']}/models"
        headers = self._build_openai_headers(api_key, service)
        rec = self._recommended_models(service)
        priority = {m: idx for idx, m in enumerate(rec)}

        try:
            async with _build_httpx_client(20.0, self.effective_proxy()) as client:
                resp = await client.get(url, headers=headers)
                if resp.status_code != 200:
                    raise RuntimeError(_format_api_http_error(resp.status_code, resp.text, api_key, service=service))
                data = resp.json()
        except httpx.TimeoutException as exc:
            raise RuntimeError(f"Таймаут при загрузке списка моделей {svc_meta['name']}.") from exc
        except (httpx.ConnectError, httpx.ProxyError) as exc:
            raise RuntimeError(f"Не удалось подключиться к {svc_meta['name']}. Проверьте интернет или прокси.") from exc

        raw_items = data.get("data") if isinstance(data, dict) else (data if isinstance(data, list) else [])
        found: list[dict[str, Any]] = []
        seen: set[str] = set()
        filtered_out = 0

        for item in raw_items or []:
            if not isinstance(item, dict):
                continue
            mid = str(item.get("id") or "").strip()
            if not mid or mid in seen or not _GENERIC_MODEL_ID_RE.match(mid):
                continue
            # Для OpenRouter оставляем только бесплатные (:free) модели
            if service == "openrouter":
                if not (mid.endswith(":free") or mid == "openrouter/free"):
                    filtered_out += 1
                    continue
            if _NON_TEXT_MODEL_RE.search(mid) and mid not in GEMINI_MODEL_META:
                filtered_out += 1
                continue
            seen.add(mid)
            meta = GEMINI_MODEL_META.get(mid, {})
            hint = meta.get("hint") or str(item.get("name") or "").strip()
            if hint == mid:
                hint = ""
            h = self.get_model_health(mid)
            found.append({
                "id": mid,
                "label": f"{mid} ({hint}) [Free]" if hint else f"{mid} [Free]",
                "short_name": format_short_gemini_name(mid),
                "tier": "free",
                "hint": hint,
                "health_status": h["status"],
                "health_label": h["label"],
            })

        # Если рекомендованные модели не попали или список пуст, добавим их для надёжности
        if not found:
            for mid in rec:
                meta = GEMINI_MODEL_META.get(mid, {})
                hint = meta.get("hint", "")
                h = self.get_model_health(mid)
                found.append({
                    "id": mid,
                    "label": f"{mid} ({hint}) [Free]" if hint else f"{mid} [Free]",
                    "short_name": format_short_gemini_name(mid),
                    "tier": "free",
                    "hint": hint,
                    "health_status": h["status"],
                    "health_label": h["label"],
                })

        found.sort(key=lambda x: (priority.get(x["id"], 999), x["id"]))
        # Ограничиваем слишком длинные каталоги (например NVIDIA/OpenRouter) до 60 лучших, всегда сохраняя рекомендованные
        if len(found) > 60:
            found = found[:60]

        return {
            "models": found,
            "plan": "free",
            "filtered_out_count": filtered_out,
            "filtered_legacy": 0,
            "filtered_paid": filtered_out if service == "openrouter" else 0,
        }

    async def list_available_models_with_meta(self) -> dict[str, Any]:
        svc = self.effective_api_service()
        svc_meta = get_service_meta(svc)
        api_key, _ = self._get_api_key_and_source()
        if not api_key:
            raise RuntimeError(f"Сначала сохраните API-ключ для {svc_meta['name']}.")

        if svc_meta["transport"] == "openai":
            return await self._list_openai_models_with_meta(svc, api_key)

        url = f"{GEMINI_API_BASE}?pageSize=100"
        headers = {"x-goog-api-key": api_key}
        try:
            async with _build_httpx_client(20.0, self.effective_proxy()) as client:
                resp = await client.get(url, headers=headers)
                if resp.status_code != 200:
                    raise RuntimeError(_format_api_http_error(resp.status_code, resp.text, api_key, service="gemini"))

                data = resp.json()
                raw_models = data.get("models") if isinstance(data, dict) else []
                current_candidates: list[tuple[str, dict[str, Any]]] = []
                seen: set[str] = set()
                filtered_legacy = 0

                for item in raw_models or []:
                    if not isinstance(item, dict):
                        continue
                    methods = item.get("supportedGenerationMethods") or []
                    if "generateContent" not in methods:
                        continue
                    name = str(item.get("name") or "").strip()
                    if name.startswith("models/"):
                        name = name[len("models/"):]
                    if not _MODEL_ID_RE.match(name):
                        continue
                    if _NON_TEXT_MODEL_RE.search(name):
                        continue
                    if name in seen:
                        continue
                    seen.add(name)

                    major, _ = self._parse_model_version(name)
                    if major < _MIN_CURRENT_MAJOR_VERSION or _SNAPSHOT_SUFFIX_RE.search(name):
                        if name not in GEMINI_MODEL_META:
                            filtered_legacy += 1
                            continue
                    current_candidates.append((name, item))

                plan = await self._detect_api_plan(
                    client,
                    api_key,
                    [n for n, _ in current_candidates],
                )
        except httpx.TimeoutException as exc:
            raise RuntimeError("Таймаут при загрузке списка моделей Gemini.") from exc
        except (httpx.ConnectError, httpx.ProxyError) as exc:
            raise RuntimeError("Не удалось подключиться к Gemini API. Проверьте интернет или прокси.") from exc

        found: list[dict[str, Any]] = []
        filtered_paid = 0
        for name, item in current_candidates:
            is_paid_only = self._is_paid_only_model(name)
            if plan == "free" and is_paid_only:
                filtered_paid += 1
                continue
            meta = GEMINI_MODEL_META.get(name, {})
            display = str(item.get("displayName") or name).strip()
            tier = meta.get("tier") or ("paid" if is_paid_only else "free")
            hint = meta.get("hint") or display
            tier_badge = " [Free]" if tier == "free" else (" [Платная]" if tier == "paid" else "")
            h = self.get_model_health(name)
            found.append({
                "id": name,
                "label": f"{name} ({hint}){tier_badge}" if hint and hint != name else f"{name}{tier_badge}",
                "short_name": format_short_gemini_name(name),
                "tier": tier,
                "hint": hint,
                "health_status": h["status"],
                "health_label": h["label"],
            })

        priority = {m: idx for idx, m in enumerate(RECOMMENDED_GEMINI_MODELS)}
        found.sort(
            key=lambda x: (
                priority.get(x["id"], 999),
                -self._parse_model_version(x["id"])[0],
                -self._parse_model_version(x["id"])[1],
                x["id"],
            )
        )
        return {
            "models": found,
            "plan": plan,
            "filtered_out_count": filtered_legacy + filtered_paid,
            "filtered_legacy": filtered_legacy,
            "filtered_paid": filtered_paid,
        }

    async def list_available_models(self) -> list[dict[str, Any]]:
        res = await self.list_available_models_with_meta()
        return list(res["models"])

    def _is_model_on_cooldown(
        self,
        model_id: str,
        *,
        service: str | None = None,
        api_key: str | None = None,
    ) -> bool:
        skey = self._scoped_model_key(model_id, service=service, api_key=api_key)
        entry = self._usage_by_model.get(skey) or {}
        limited_until = float(entry.get("rate_limited_until", 0.0) or 0.0)
        return limited_until > time.time()

    async def _send_single_model(
        self,
        target_model: str,
        api_key: str,
        messages: list[dict[str, Any]],
        eff_timeout: float,
        *,
        service: str | None = None,
        temperature: float = 0.4,
        max_tokens: int = 2048,
        top_p: float = 0.9,
    ) -> tuple[str, int]:
        svc = (service or self.effective_api_service()).strip().lower()
        svc_meta = get_service_meta(svc)
        is_oai = svc_meta["transport"] == "openai"

        if is_oai:
            url = f"{svc_meta['base_url']}/chat/completions"
            headers = self._build_openai_headers(api_key, svc)
            payload = _messages_to_openai_payload(
                messages,
                model=target_model,
                temperature=temperature,
                max_tokens=max_tokens,
                top_p=top_p,
                stream=False,
            )
        else:
            url = f"{GEMINI_API_BASE}/{target_model}:generateContent"
            headers = {
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            }
            payload = _messages_to_gemini_payload(
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                top_p=top_p,
            )

        t0 = time.monotonic()
        scope_key = self._build_scope_key(svc, api_key)
        self._remember_probe_context(scope_key)
        try:
            async with _build_httpx_client(eff_timeout, self.effective_proxy()) as client:
                resp = await client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            self._record_rate_limit(target_model, 45, status_code=504, service=svc, api_key=api_key)
            err = RuntimeError(f"Таймаут ответа {svc_meta['name']} ({int(eff_timeout)} с).")
            setattr(err, "status_code", 504)
            raise err from exc
        except (httpx.ConnectError, httpx.ProxyError) as exc:
            self._set_model_health(target_model, status="error", status_code=0, message="Нет связи", service=svc, api_key=api_key)
            raise RuntimeError(
                f"Не удалось подключиться к {svc_meta['name']}. Проверьте интернет или настройки прокси."
            ) from exc
        except Exception as exc:
            self._set_model_health(target_model, status="error", status_code=0, message="Сетевая ошибка", service=svc, api_key=api_key)
            raise RuntimeError(f"Сетевая ошибка {svc_meta['name']}: {_sanitize_error_text(str(exc), api_key)}") from exc

        latency_ms = int((time.monotonic() - t0) * 1000)
        if resp.status_code != 200:
            if resp.status_code == 429:
                retry_sec = _parse_retry_after_seconds(resp.headers, resp.text)
                self._record_rate_limit(target_model, retry_sec, status_code=429, service=svc, api_key=api_key)
            elif resp.status_code in (500, 502, 503, 504):
                self._record_rate_limit(target_model, 30, status_code=resp.status_code, service=svc, api_key=api_key)
            elif resp.status_code == 404:
                self._record_rate_limit(target_model, 300, status_code=404, service=svc, api_key=api_key)
            elif resp.status_code == 400:
                self._record_rate_limit(target_model, 60, status_code=400, service=svc, api_key=api_key)
            else:
                self._set_model_health(
                    target_model,
                    status="error",
                    status_code=resp.status_code,
                    latency_ms=latency_ms,
                    service=svc,
                    api_key=api_key,
                )
            err = RuntimeError(_format_api_http_error(resp.status_code, resp.text, api_key, service=svc))
            setattr(err, "status_code", resp.status_code)
            raise err

        try:
            data = resp.json()
        except Exception as exc:
            raise RuntimeError(f"{svc_meta['name']} вернул некорректный JSON.") from exc

        out_text = _extract_openai_text(data) if is_oai else _extract_gemini_text(data)
        if not out_text:
            raise RuntimeError(f"{svc_meta['name']} вернул пустой ответ.")

        self._set_last_used_for_service(svc, target_model, api_key=api_key)
        self._get_scope_state(scope_key)["runtime_engine"] = "gemini"
        p_tok, o_tok, tot_tok = _extract_usage_tokens(data)
        self._record_usage_success(
            target_model,
            prompt_tokens=p_tok,
            output_tokens=o_tok,
            total_tokens=tot_tok,
            latency_ms=latency_ms,
            service=svc,
            api_key=api_key,
        )
        return out_text, latency_ms

    async def probe_models(self, *, if_stale_seconds: float = 0.0) -> dict[str, Any]:
        """Параллельно проверяет реальную доступность всех моделей активного сервиса и ключа коротким запросом.
        Если задан if_stale_seconds > 0 и полная проверка для этого ключа уже проходила недавно — возвращает кэш.
        """
        svc = self.effective_api_service()
        svc_meta = get_service_meta(svc)
        api_key, _ = self._get_api_key_and_source()
        if not api_key:
            raise RuntimeError(f"Сначала сохраните API-ключ для {svc_meta['name']}.")

        scope_key = self._build_scope_key(svc, api_key)
        scope_state = self._get_scope_state(scope_key)
        now = time.time()
        last_ts = float(scope_state["last_full_probe_ts"])
        if if_stale_seconds > 0 and last_ts > 0 and (now - last_ts) < if_stale_seconds:
            return self.get_status()

        async with self._get_probe_lock(scope_key):
            now2 = time.time()
            last_ts2 = float(scope_state["last_full_probe_ts"])
            if if_stale_seconds > 0 and last_ts2 > 0 and (now2 - last_ts2) < if_stale_seconds:
                return self.get_status()

            probe_msgs = [{"role": "user", "content": "OK"}]

            async def _probe_one(mid: str) -> None:
                if if_stale_seconds > 0:
                    h = self.get_model_health(mid, service=svc, api_key=api_key)
                    if h["status_code"] == 429 and h["cooldown_seconds"] > 0:
                        return
                try:
                    await self._send_single_model(mid, api_key, probe_msgs, 8.0, service=svc, max_tokens=16)
                except Exception:
                    pass

            rec = self._recommended_models(svc)
            cur_m = self.effective_model()
            models_to_probe = list(rec)
            if cur_m not in models_to_probe:
                models_to_probe.insert(0, cur_m)

            await asyncio.gather(*(_probe_one(m) for m in models_to_probe))
            done_ts = time.time()
            scope_state["last_full_probe_ts"] = done_ts
            if self.effective_auto_switch():
                best_ok = next((m for m in rec if self.get_model_health(m, service=svc, api_key=api_key)["status"] == "ok"), "")
                if best_ok:
                    self._set_last_used_for_service(svc, best_ok, api_key=api_key)
                    scope_state["runtime_engine"] = "gemini"
                else:
                    scope_state["runtime_engine"] = "local"
            return self.get_status()

    async def _smart_probe_current_scope(self, *, active_window_seconds: float = 300.0) -> list[str]:
        if not self.is_active():
            return []
        svc = self.effective_api_service()
        api_key, _ = self._get_api_key_and_source()
        if not api_key:
            return []
        scope_key = self._build_scope_key(svc, api_key)
        scope_state = self._get_scope_state(scope_key)
        now = time.time()
        last_act = float(scope_state["last_activity_ts"])
        if last_act <= 0.0 or (now - last_act) > active_window_seconds:
            return []

        def _needs_503_recheck(mid: str) -> bool:
            h = self.get_model_health(mid, service=svc, api_key=api_key)
            return h["status"] == "busy" and h["status_code"] in (503, 504) and h["cooldown_seconds"] == 0

        rec = self._recommended_models(svc)
        targets: list[str] = []
        if self.effective_auto_switch():
            if scope_state["runtime_engine"] == "local":
                search_slice = list(rec)
            else:
                last_m = self._get_last_used_for_service(svc, api_key=api_key)
                cur = last_m if last_m in rec else ""
                cur_idx = rec.index(cur) if cur else len(rec)
                search_slice = rec[:cur_idx]
            targets = [m for m in search_slice if _needs_503_recheck(m)]
        else:
            cur_m = self.effective_model()
            if _needs_503_recheck(cur_m):
                targets = [cur_m]

        if not targets:
            return []

        probed: list[str] = []
        async with self._get_probe_lock(scope_key):
            probe_msgs = [{"role": "user", "content": "OK"}]
            for mid in targets:
                probed.append(mid)
                try:
                    await self._send_single_model(mid, api_key, probe_msgs, 10.0, service=svc, max_tokens=16)
                    self._set_last_used_for_service(svc, mid, api_key=api_key)
                    scope_state["runtime_engine"] = "gemini"
                    break
                except Exception:
                    pass
        return probed

    async def smart_probe_once(self, *, active_window_seconds: float = 300.0) -> list[str]:
        """
        Умный пинг с нулевым расходом в простое и изоляцией по ключам:
        - Если вызван в контексте конкретного пользователя — проверяет только его ключ.
        - Если вызван фоновым циклом без контекста — проверяет только активные за последние 5 минут ключи.
        """
        now = time.time()
        cutoff = now - active_window_seconds
        for sk in [k for k, (ts, _) in self._recent_probe_contexts.items() if ts < cutoff]:
            self._recent_probe_contexts.pop(sk, None)

        if self._user_ctx() is not None:
            return await self._smart_probe_current_scope(active_window_seconds=active_window_seconds)

        all_probed: list[str] = []
        snapshots = list(self._recent_probe_contexts.values())
        if not snapshots:
            return await self._smart_probe_current_scope(active_window_seconds=active_window_seconds)
        for _ts, ctx_snap in snapshots:
            tok = active_gemini_user_ctx.set(dict(ctx_snap) if isinstance(ctx_snap, dict) else None)
            try:
                all_probed.extend(
                    await self._smart_probe_current_scope(active_window_seconds=active_window_seconds)
                )
            finally:
                active_gemini_user_ctx.reset(tok)
        return all_probed

    async def run_auto_probe_loop(self, interval_seconds: float = 60.0) -> None:
        """Фоновый умный пинг раз в 60 с только во время активной игры (в простое — 0 запросов)."""
        self._wake_event = asyncio.Event()
        while True:
            self._wake_event.clear()
            try:
                await asyncio.wait_for(self._wake_event.wait(), timeout=interval_seconds)
            except asyncio.TimeoutError:
                pass
            if self.is_active():
                try:
                    await self.smart_probe_once()
                except Exception:
                    pass

    async def complete_messages(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float = 0.4,
        max_tokens: int = 2048,
        top_p: float = 0.9,
        timeout: int | None = None,
        allow_failover: bool | None = None,
    ) -> str:
        svc = self.effective_api_service()
        svc_meta = get_service_meta(svc)
        api_key, _ = self._get_api_key_and_source()
        if not api_key:
            raise RuntimeError(f"API-ключ для {svc_meta['name']} не задан.")

        self.last_activity_ts = time.time()
        eff_timeout = float(timeout or self.timeout_seconds)

        rec = self._recommended_models(svc)
        use_auto = self.effective_auto_switch() if allow_failover is None else bool(allow_failover)
        if not use_auto:
            candidates = [self.effective_model()]
        else:
            candidates = [m for m in rec if not self._is_model_on_cooldown(m)]
            if not candidates:
                candidates = list(rec)

        cascade_budget = max(eff_timeout, 75.0) if (use_auto and len(candidates) > 1) else max(eff_timeout, 30.0)
        deadline = time.monotonic() + cascade_budget
        last_exc: Exception | None = None
        for idx, model_id in enumerate(candidates):
            remaining = deadline - time.monotonic()
            if idx > 0 and remaining < 4.0:
                break
            rem_count = len(candidates) - idx
            has_more = use_auto and (rem_count > 1)
            if has_more:
                fair_share = remaining / max(2, rem_count)
                per_step_cap = min(15.0, max(9.0, fair_share))
                step_timeout = min(per_step_cap, max(7.0, remaining))
            else:
                step_timeout = min(eff_timeout, max(12.0, remaining))
            max_attempts = 2 if (idx == 0 and not use_auto) else 1
            for attempt in range(max_attempts):
                try:
                    out_text, _ = await self._send_single_model(
                        model_id,
                        api_key,
                        messages,
                        step_timeout,
                        service=svc,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        top_p=top_p,
                    )
                    return out_text
                except Exception as exc:
                    last_exc = exc
                    code = getattr(exc, "status_code", 0)
                    if attempt == 0 and max_attempts > 1 and code in (500, 502, 503, 504):
                        await asyncio.sleep(1.2)
                        continue
                    if code in (401, 402, 403) or (code == 400 and not use_auto):
                        raise
                    break

        if last_exc is not None:
            raise last_exc
        raise RuntimeError(f"Не удалось получить ответ от {svc_meta['name']}.")

    async def _stream_single_model(
        self,
        target_model: str,
        api_key: str,
        messages: list[dict[str, Any]],
        eff_timeout: float,
        cancel_event: asyncio.Event | None = None,
        *,
        service: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 2048,
        top_p: float = 0.9,
    ) -> AsyncIterator[str]:
        svc = (service or self.effective_api_service()).strip().lower()
        svc_meta = get_service_meta(svc)
        is_oai = svc_meta["transport"] == "openai"

        if is_oai:
            url = f"{svc_meta['base_url']}/chat/completions"
            headers = self._build_openai_headers(api_key, svc)
            payload = _messages_to_openai_payload(
                messages,
                model=target_model,
                temperature=temperature,
                max_tokens=max_tokens,
                top_p=top_p,
                stream=True,
            )
        else:
            url = f"{GEMINI_API_BASE}/{target_model}:streamGenerateContent?alt=sse"
            headers = {
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            }
            payload = _messages_to_gemini_payload(
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                top_p=top_p,
            )

        t0 = time.monotonic()
        scope_key = self._build_scope_key(svc, api_key)
        self._remember_probe_context(scope_key)
        p_tok = 0
        o_tok = 0
        tot_tok = 0
        yielded_any = False

        try:
            async with _build_httpx_client(eff_timeout, self.effective_proxy()) as client:
                async with client.stream("POST", url, headers=headers, json=payload) as resp:
                    if resp.status_code != 200:
                        raw_body = (await resp.aread()).decode("utf-8", errors="replace")
                        latency_ms = int((time.monotonic() - t0) * 1000)
                        if resp.status_code == 429:
                            retry_sec = _parse_retry_after_seconds(resp.headers, raw_body)
                            self._record_rate_limit(target_model, retry_sec, status_code=429, service=svc, api_key=api_key)
                        elif resp.status_code in (500, 502, 503, 504):
                            self._record_rate_limit(target_model, 30, status_code=resp.status_code, service=svc, api_key=api_key)
                        elif resp.status_code == 404:
                            self._record_rate_limit(target_model, 300, status_code=404, service=svc, api_key=api_key)
                        elif resp.status_code == 400:
                            self._record_rate_limit(target_model, 60, status_code=400, service=svc, api_key=api_key)
                        else:
                            self._set_model_health(
                                target_model,
                                status="error",
                                status_code=resp.status_code,
                                latency_ms=latency_ms,
                                service=svc,
                                api_key=api_key,
                            )
                        err = RuntimeError(_format_api_http_error(resp.status_code, raw_body, api_key, service=svc))
                        setattr(err, "status_code", resp.status_code)
                        raise err

                    async for line in resp.aiter_lines():
                        if cancel_event is not None and cancel_event.is_set():
                            break
                        if not line:
                            continue
                        stripped = line.strip()
                        if not stripped.startswith("data:"):
                            continue
                        data_str = stripped[5:].strip()
                        if not data_str or data_str == "[DONE]":
                            continue
                        try:
                            chunk = json.loads(data_str)
                        except Exception:
                            continue
                        cp, co, ct = _extract_usage_tokens(chunk)
                        if ct > 0 or cp > 0 or co > 0:
                            p_tok, o_tok, tot_tok = cp, co, ct
                        piece = _extract_openai_stream_delta(chunk) if is_oai else _extract_gemini_stream_delta(chunk)
                        if piece:
                            yielded_any = True
                            yield piece
        except httpx.TimeoutException as exc:
            if not yielded_any:
                self._record_rate_limit(target_model, 45, status_code=504, service=svc, api_key=api_key)
                err = RuntimeError(f"Таймаут ответа {svc_meta['name']} ({int(eff_timeout)} с).")
                setattr(err, "status_code", 504)
                raise err from exc
        except (httpx.ConnectError, httpx.ProxyError) as exc:
            if not yielded_any:
                self._set_model_health(target_model, status="error", status_code=0, message="Нет связи", service=svc, api_key=api_key)
                raise RuntimeError(
                    f"Не удалось подключиться к {svc_meta['name']}. Проверьте интернет или настройки прокси."
                ) from exc
        except RuntimeError:
            raise
        except Exception as exc:
            if not yielded_any:
                self._set_model_health(target_model, status="error", status_code=0, message="Сетевая ошибка", service=svc, api_key=api_key)
                raise RuntimeError(f"Сетевая ошибка {svc_meta['name']}: {_sanitize_error_text(str(exc), api_key)}") from exc

        if not yielded_any:
            if cancel_event is not None and cancel_event.is_set():
                return
            raise RuntimeError(f"{svc_meta['name']} вернул пустой ответ.")

        latency_ms = int((time.monotonic() - t0) * 1000)
        self._set_last_used_for_service(svc, target_model, api_key=api_key)
        self._get_scope_state(scope_key)["runtime_engine"] = "gemini"
        self._record_usage_success(
            target_model,
            prompt_tokens=p_tok,
            output_tokens=o_tok,
            total_tokens=tot_tok,
            latency_ms=latency_ms,
            service=svc,
            api_key=api_key,
        )

    async def stream_messages(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float = 0.7,
        max_tokens: int = 2048,
        top_p: float = 0.9,
        timeout: int | None = None,
        allow_failover: bool | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[str]:
        svc = self.effective_api_service()
        svc_meta = get_service_meta(svc)
        api_key, _ = self._get_api_key_and_source()
        if not api_key:
            raise RuntimeError(f"API-ключ для {svc_meta['name']} не задан.")

        self.last_activity_ts = time.time()
        eff_timeout = float(timeout or self.timeout_seconds)

        rec = self._recommended_models(svc)
        use_auto = self.effective_auto_switch() if allow_failover is None else bool(allow_failover)
        if not use_auto:
            candidates = [self.effective_model()]
        else:
            candidates = [m for m in rec if not self._is_model_on_cooldown(m)]
            if not candidates:
                candidates = list(rec)

        cascade_budget = max(eff_timeout, 80.0) if (use_auto and len(candidates) > 1) else max(eff_timeout, 35.0)
        deadline = time.monotonic() + cascade_budget
        last_exc: Exception | None = None
        for idx, model_id in enumerate(candidates):
            remaining = deadline - time.monotonic()
            if idx > 0 and remaining < 4.0:
                break
            rem_count = len(candidates) - idx
            has_more = use_auto and (rem_count > 1)
            if has_more:
                fair_share = remaining / max(2, rem_count)
                per_step_cap = min(16.0, max(10.0, fair_share))
                step_timeout = min(per_step_cap, max(8.0, remaining))
            else:
                step_timeout = min(eff_timeout, max(12.0, remaining))
            max_attempts = 2 if (idx == 0 and not use_auto) else 1
            for attempt in range(max_attempts):
                emitted_here = False
                try:
                    async for piece in self._stream_single_model(
                        model_id,
                        api_key,
                        messages,
                        step_timeout,
                        cancel_event=cancel_event,
                        service=svc,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        top_p=top_p,
                    ):
                        emitted_here = True
                        yield piece
                    return
                except Exception as exc:
                    if emitted_here:
                        return
                    last_exc = exc
                    code = getattr(exc, "status_code", 0)
                    if attempt == 0 and max_attempts > 1 and code in (500, 502, 503, 504):
                        await asyncio.sleep(1.2)
                        continue
                    if code in (401, 402, 403) or (code == 400 and not use_auto):
                        raise
                    break

        if last_exc is not None:
            raise last_exc
        raise RuntimeError(f"Не удалось получить ответ от {svc_meta['name']}.")

    async def test_connection(self, model: str | None = None) -> dict[str, Any]:
        t0 = time.monotonic()
        svc = self.effective_api_service()
        svc_meta = get_service_meta(svc)
        api_key, _ = self._get_api_key_and_source()
        if not api_key:
            self.last_error = f"API-ключ для {svc_meta['name']} не задан."
            return {
                "ok": False,
                "latency_ms": 0,
                "error": self.last_error,
                "model": self.effective_model(),
                "api_service": svc,
                "auto_switch": self.effective_auto_switch(),
                "usage": self.get_model_usage(self.effective_model()),
            }

        auto_on = self.effective_auto_switch()
        rec = self._recommended_models(svc)
        test_msgs = [{"role": "user", "content": "Ответь строго одним словом без пояснений: OK"}]

        if auto_on:
            last_m = self._get_last_used_for_service(svc)
            last_ok = bool(
                last_m
                and not self._is_model_on_cooldown(last_m)
                and self.get_model_health(last_m)["status"] not in ("busy", "error")
            )
            primary = last_m if last_ok else self._pick_auto_candidate_preview(svc)
            if not primary or primary == "local":
                primary = next((m for m in rec if not self._is_model_on_cooldown(m)), rec[0])
            candidates = [primary] + [m for m in rec if m != primary and not self._is_model_on_cooldown(m)]
            if not candidates:
                candidates = list(rec)
        else:
            target = validate_model_id(model, service=svc) if model else self.effective_model()
            candidates = [target]

        last_exc: Exception | None = None
        last_tried = candidates[0]
        for model_id in candidates:
            last_tried = model_id
            try:
                reply, _ = await self._send_single_model(
                    model_id,
                    api_key,
                    test_msgs,
                    20.0,
                    service=svc,
                    temperature=0.0,
                    max_tokens=64,
                    top_p=0.9,
                )
                ms = int((time.monotonic() - t0) * 1000)
                self.last_error = ""
                return {
                    "ok": True,
                    "latency_ms": ms,
                    "reply_preview": reply[:80],
                    "model": model_id,
                    "api_service": svc,
                    "auto_switch": auto_on,
                    "usage": self.get_model_usage(model_id),
                }
            except Exception as exc:
                last_exc = exc
                code = getattr(exc, "status_code", 0)
                if code in (0, 400, 401, 402, 403):
                    break

        ms = int((time.monotonic() - t0) * 1000)
        self.last_error = str(last_exc or f"{svc_meta['name']} не ответил.")[:260]
        return {
            "ok": False,
            "latency_ms": ms,
            "error": self.last_error,
            "model": last_tried,
            "api_service": svc,
            "auto_switch": auto_on,
            "usage": self.get_model_usage(last_tried),
        }


class HybridLogicEngine(BaseLLMEngine):
    """
    Обёртка над локальным движком:
    - Для complete_once (логика мира, Мастер истории, графы, часы, анализ хода) использует прямой Gemini API,
      если режим включён и задан API-ключ, с АВТОМАТИЧЕСКИМ откатом на локальную модель при любой ошибке/таймауте.
    - При временном откате на локальную модель помечает runtime_engine="local" (кнопка выбора API НЕ исчезает!).
    - Для stream_generate (живой текст сцены и чата) ВСЕГДА использует локальную модель.
    """

    def __init__(
        self,
        local_llm: BaseLLMEngine,
        cli_mgr: GeminiCLIManager,
        gen_queue: Any = None,
    ) -> None:
        self.local_llm = local_llm
        self.cli_mgr = cli_mgr
        self.gen_queue = gen_queue

    def load(self) -> None:
        self.local_llm.load()

    def info(self) -> dict[str, Any]:
        base = dict(self.local_llm.info())
        base["logic_engine"] = "gemini_api" if (self.cli_mgr.is_active() and self.cli_mgr.runtime_engine == "gemini") else "local"
        return base

    async def complete_once(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int,
        top_p: float,
        enable_thinking: bool | None = None,
    ) -> str:
        if self.cli_mgr.is_active():
            try:
                out = await self.cli_mgr.complete_messages(
                    messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    top_p=top_p,
                )
                if out and out.strip():
                    self.cli_mgr.success_count += 1
                    self.cli_mgr.last_error = ""
                    self.cli_mgr.runtime_engine = "gemini"
                    return out
            except Exception as exc:
                self.cli_mgr.fallback_count += 1
                self.cli_mgr.runtime_engine = "local"
                self.cli_mgr.last_error = f"Временный откат на локальную модель: {str(exc)[:180]}"

        if self.gen_queue is None:
            return await self.local_llm.complete_once(
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                top_p=top_p,
                enable_thinking=enable_thinking,
            )

        from .queue_manager import QueueFullError

        try:
            acquired, waiter = self.gen_queue.enqueue(label="фоновым анализом локальной модели")
        except QueueFullError as exc:
            raise RuntimeError(str(exc)) from exc

        slot_held = acquired
        try:
            if not slot_held and waiter is not None:
                await waiter.future
                slot_held = True
                waiter = None
            return await self.local_llm.complete_once(
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                top_p=top_p,
                enable_thinking=enable_thinking,
            )
        finally:
            if slot_held:
                self.gen_queue.release()
            elif waiter is not None:
                self.gen_queue.cancel_waiter(waiter)

    async def stream_generate(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int,
        top_p: float,
        enable_thinking: bool | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[str]:
        async for token in self.local_llm.stream_generate(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            top_p=top_p,
            enable_thinking=enable_thinking,
            cancel_event=cancel_event,
        ):
            yield token
