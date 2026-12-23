from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(env_path: Path) -> None:
    """Простой парсер .env без обязательных внешних зависимостей."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv(BASE_DIR / ".env")


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    # Движок инференса: transformers | llama_cpp | openai_compat | mock
    llm_backend: str = os.getenv("LLM_BACKEND", "transformers").strip().lower()

    # Имя модели Hugging Face или OpenAI-совместимого сервера
    model_name: str = os.getenv("MODEL_NAME", "Qwen/Qwen2.5-7B-Instruct").strip()

    # Настройки для transformers
    device: str = os.getenv("DEVICE", "auto").strip().lower()
    load_in_4bit: bool = _env_bool("LOAD_IN_4BIT", False)
    preload_model: bool = _env_bool("PRELOAD_MODEL", False)

    # Настройки для llama_cpp (GGUF)
    gguf_model_path: str = os.getenv("GGUF_MODEL_PATH", "").strip()
    gguf_n_ctx: int = int(os.getenv("GGUF_N_CTX", "4096"))
    gguf_n_gpu_layers: int = int(os.getenv("GGUF_N_GPU_LAYERS", "-1"))

    # Настройки для openai_compat (llama-server, Ollama, vLLM, LM Studio)
    openai_base_url: str = os.getenv(
        "OPENAI_BASE_URL", "http://127.0.0.1:11434/v1"
    ).rstrip("/")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "local").strip()

    # Автозапуск и управление llama-server из веб-интерфейса
    llama_autostart: bool = _env_bool("LLAMA_AUTOSTART", True)
    llama_server_exe: str = os.getenv("LLAMA_SERVER_EXE", "").strip()
    llama_models_dir: str = os.getenv("LLAMA_MODELS_DIR", "").strip()
    llama_default_args: str = os.getenv(
        "LLAMA_DEFAULT_ARGS", "-ngl 99 -c 8192 -ctk q8_0 -ctv q8_0"
    ).strip()
    llama_port: int = int(os.getenv("LLAMA_PORT", "8080"))

    # Параметры генерации по умолчанию
    default_system_prompt: str = os.getenv(
        "DEFAULT_SYSTEM_PROMPT",
        "Ты — полезный и точный ИИ-ассистент. Отвечай понятно и по делу.",
    )
    default_temperature: float = float(os.getenv("DEFAULT_TEMPERATURE", "0.7"))
    default_max_tokens: int = int(os.getenv("DEFAULT_MAX_TOKENS", "2048"))
    default_top_p: float = float(os.getenv("DEFAULT_TOP_P", "0.9"))
    default_min_p: float = float(os.getenv("DEFAULT_MIN_P", "0.05"))
    # Системный запрет всех языков, кроме русского и английского (GBNF-грамматика в llama-server)
    enforce_ru_en_only: bool = _env_bool("ENFORCE_RU_EN_ONLY", True)

    # Веб-поиск (опционально)
    web_search_max_results: int = int(os.getenv("WEB_SEARCH_MAX_RESULTS", "5"))
    search_proxy: str = os.getenv("SEARCH_PROXY", "").strip()
    tavily_api_key: str = os.getenv("TAVILY_API_KEY", "").strip()

    # Авторизация и безопасность
    allow_registration: bool = _env_bool("ALLOW_REGISTRATION", True)
    session_ttl_hours: int = int(os.getenv("SESSION_TTL_HOURS", "168"))
    admin_username: str = os.getenv("ADMIN_USERNAME", "").strip()
    admin_password: str = os.getenv("ADMIN_PASSWORD", "").strip()
    encrypt_data_at_rest: bool = _env_bool("ENCRYPT_DATA_AT_REST", True)
    data_encryption_key: str = os.getenv("DATA_ENCRYPTION_KEY", "").strip()

    # Почта (SMTP) для кодов подтверждения регистрации, смены почты и пароля
    smtp_host: str = os.getenv("SMTP_HOST", "").strip()
    smtp_port: int = int(os.getenv("SMTP_PORT", "465"))
    smtp_user: str = os.getenv("SMTP_USER", "").strip()
    smtp_password: str = os.getenv("SMTP_PASSWORD", "").strip()
    smtp_from: str = os.getenv("SMTP_FROM", "").strip()
    smtp_use_ssl: bool = _env_bool("SMTP_USE_SSL", True)
    email_code_ttl_minutes: int = int(os.getenv("EMAIL_CODE_TTL_MINUTES", "10"))

    # Очередь запросов к GPU
    max_concurrent_generations: int = int(os.getenv("MAX_CONCURRENT_GENERATIONS", "1"))
    max_queue_size: int = int(os.getenv("MAX_QUEUE_SIZE", "10"))

    # Веб-сервер и БД
    host: str = os.getenv("HOST", "127.0.0.1").strip()
    port: int = int(os.getenv("PORT", "8000"))
    db_path: Path = Path(os.getenv("DB_PATH", str(BASE_DIR / "data" / "chats.db")))


settings = Settings()
