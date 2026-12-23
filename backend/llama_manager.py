from __future__ import annotations

import asyncio
import atexit
import os
import shlex
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .config import BASE_DIR, Settings
from .database import ChatDatabase

# Флаги, которыми управляет сам менеджер (их нельзя дублировать в пользовательских аргументах)
_RESERVED_FLAGS_WITH_VALUE = {"-m", "--model", "--host", "--port"}


def _resolve_port(settings: Settings) -> int:
    if settings.llama_port > 0:
        return settings.llama_port
    parsed = urlparse(settings.openai_base_url)
    return parsed.port or 8080


def _resolve_config_path(raw: str) -> Path:
    p = Path(raw).expanduser()
    if not p.is_absolute():
        p = BASE_DIR / p
    return p


def _detect_llama_exe(settings: Settings) -> Path | None:
    if settings.llama_server_exe:
        p = _resolve_config_path(settings.llama_server_exe)
        if p.is_file():
            return p

    candidates = [
        BASE_DIR / "llama-server" / "llama-server.exe",
        BASE_DIR / "llama-server" / "llama-server",
        BASE_DIR / "llama-server.exe",
        BASE_DIR / "llama-server",
        BASE_DIR.parent / "local-llm-server" / "llama-server.exe",
        BASE_DIR.parent / "local-llm-server" / "llama-server",
    ]
    for c in candidates:
        if c.is_file():
            return c
    return None


def _detect_models_dir(settings: Settings, exe_path: Path | None) -> Path | None:
    if settings.llama_models_dir:
        p = _resolve_config_path(settings.llama_models_dir)
        if p.is_dir():
            return p
    local_models = BASE_DIR / "models"
    if local_models.is_dir():
        return local_models
    if exe_path is not None and exe_path.parent.is_dir():
        return exe_path.parent
    sibling = BASE_DIR.parent / "local-llm-server"
    return sibling if sibling.is_dir() else None


def sanitize_extra_args(raw_args: str) -> list[str]:
    """Безопасно разбирает строку аргументов без shell=True и вырезает зарезервированные флаги."""
    text = (raw_args or "").strip()
    if not text:
        return []
    try:
        tokens = shlex.split(text, posix=True)
    except ValueError as exc:
        raise ValueError(f"Ошибка в синтаксисе параметров запуска: {exc}") from exc

    cleaned: list[str] = []
    skip_next = False
    for tok in tokens:
        if skip_next:
            skip_next = False
            continue
        low = tok.lower()
        if low in _RESERVED_FLAGS_WITH_VALUE:
            skip_next = True
            continue
        if any(low.startswith(f"{flag}=") for flag in _RESERVED_FLAGS_WITH_VALUE):
            continue
        cleaned.append(tok)
    return cleaned


class LlamaServerManager:
    """Управляет автозапуском, переключением .gguf моделей и перезапуском llama-server."""

    def __init__(self, settings: Settings, db: ChatDatabase) -> None:
        self.settings = settings
        self.db = db
        self.port = _resolve_port(settings)
        self.exe_path = _detect_llama_exe(settings)
        self.models_dir = _detect_models_dir(settings, self.exe_path)

        self._lock = asyncio.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._launching: bool = False
        self._status: str = "stopped" if self.exe_path else "unavailable"
        self._error: str = ""
        self._active_model: str = ""
        self._active_args: str = ""
        self._logs: deque[str] = deque(maxlen=200)

        atexit.register(self.stop_sync)

    @property
    def active_model(self) -> str:
        return self._active_model

    @property
    def health_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/health"

    def _is_proc_alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _append_log(self, line: str) -> None:
        clean = line.rstrip("\r\n")
        if clean:
            self._logs.append(clean)

    def _start_log_reader(self, proc: subprocess.Popen[str]) -> None:
        def _reader() -> None:
            if not proc.stdout:
                return
            try:
                for line in proc.stdout:
                    self._append_log(line)
            except Exception:
                pass

        threading.Thread(target=_reader, daemon=True).start()

    def list_models(self) -> list[dict[str, Any]]:
        """Возвращает список всех .gguf моделей в папке моделей + сохранённые параметры запуска."""
        self.exe_path = _detect_llama_exe(self.settings)
        self.models_dir = _detect_models_dir(self.settings, self.exe_path)
        if not self.models_dir or not self.models_dir.is_dir():
            return []

        profiles = self.db.get_model_profiles()
        found: list[Path] = []
        # Ищем в корне папки и на 1 уровень вглубь (например, models/)
        for item in self.models_dir.iterdir():
            if item.is_file() and item.suffix.lower() == ".gguf":
                found.append(item)
            elif item.is_dir() and not item.name.startswith("."):
                try:
                    for sub in item.iterdir():
                        if sub.is_file() and sub.suffix.lower() == ".gguf":
                            found.append(sub)
                except PermissionError:
                    continue

        models: list[dict[str, Any]] = []
        for path in sorted(found, key=lambda p: p.name.lower()):
            rel = path.relative_to(self.models_dir).as_posix()
            try:
                size_gb = round(path.stat().st_size / (1024**3), 2)
            except OSError:
                size_gb = 0.0
            saved_args = profiles.get(rel, self.settings.llama_default_args)
            models.append(
                {
                    "key": rel,
                    "filename": path.name,
                    "size_gb": size_gb,
                    "launch_args": saved_args,
                    "is_active": bool(self._active_model and self._active_model == rel),
                }
            )
        return models

    def _resolve_model_path(self, model_key: str) -> Path:
        if not self.models_dir or not self.models_dir.is_dir():
            raise ValueError("Папка с моделями (.gguf) не найдена.")
        candidate = (self.models_dir / model_key).resolve()
        root = self.models_dir.resolve()
        if root not in candidate.parents:
            raise ValueError("Недопустимый путь к модели.")
        if not candidate.is_file() or candidate.suffix.lower() != ".gguf":
            raise ValueError(f"Файл модели не найден: {model_key}")
        return candidate

    async def _probe_health(self) -> tuple[bool, int]:
        import httpx

        try:
            async with httpx.AsyncClient(timeout=3.0, trust_env=False) as client:
                resp = await client.get(self.health_url)
                return resp.status_code == 200, resp.status_code
        except Exception:
            return False, 0

    def stop_sync(self) -> None:
        proc = self._proc
        if proc is None:
            return
        if proc.poll() is None:
            self._append_log("[manager] Останавливаем llama-server...")
            try:
                proc.terminate()
                proc.wait(timeout=8)
            except Exception:
                try:
                    proc.kill()
                    proc.wait(timeout=4)
                except Exception:
                    pass
        self._proc = None
        if self._status not in ("unavailable", "external"):
            self._status = "stopped"

    async def stop(self) -> dict[str, Any]:
        async with self._lock:
            await asyncio.to_thread(self.stop_sync)
            self._active_model = ""
            self._active_args = ""
            self._error = ""
            return await self.get_status()

    async def _launch_and_wait(
        self,
        model_key: str,
        final_args_str: str,
        wait_timeout: float,
    ) -> None:
        """Внутренний запуск llama-server и ожидание /health == 200 (вызывается под self._lock)."""
        model_path = self._resolve_model_path(model_key)
        extra_tokens = sanitize_extra_args(final_args_str)

        if self._is_proc_alive():
            await asyncio.to_thread(self.stop_sync)
        else:
            healthy, code = await self._probe_health()
            if healthy or code == 503:
                self._status = "external"
                self._error = (
                    f"Порт {self.port} уже занят процессом llama-server, запущенным вручную. "
                    "Закройте его окно, чтобы управлять моделями из веб-интерфейса."
                )
                raise RuntimeError(self._error)

        cmd = [
            str(self.exe_path),
            "-m",
            str(model_path),
            "--host",
            "127.0.0.1",
            "--port",
            str(self.port),
            *extra_tokens,
        ]

        self._logs.clear()
        self._append_log(f"[manager] Запуск: {' '.join(cmd)}")
        self._launching = True
        self._status = "starting"
        self._error = ""
        self._active_model = model_key
        self._active_args = final_args_str

        creationflags = 0
        if os.name == "nt":
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        try:
            try:
                self._proc = subprocess.Popen(
                    cmd,
                    cwd=str(self.exe_path.parent),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=creationflags,
                )
            except Exception as exc:
                self._status = "error"
                self._error = f"Не удалось запустить llama-server: {exc}"
                raise RuntimeError(self._error) from exc

            self._start_log_reader(self._proc)

            deadline = time.monotonic() + wait_timeout
            while time.monotonic() < deadline:
                if self._proc.poll() is not None:
                    rc = self._proc.returncode
                    # Даём фоновому потоку чтения stdout дочитать последние строки ошибки
                    await asyncio.sleep(0.25)
                    self._status = "error"
                    self._error = (
                        f"llama-server завершился с кодом {rc}. Проверьте параметры и видеопамять (лог ниже)."
                    )
                    raise RuntimeError(self._error)

                healthy, _ = await self._probe_health()
                if healthy:
                    self._status = "running"
                    self._error = ""
                    return
                await asyncio.sleep(0.5)

            if self._is_proc_alive():
                await asyncio.to_thread(self.stop_sync)
            self._status = "error"
            self._error = f"Превышено время ожидания загрузки модели ({int(wait_timeout)} сек)."
            raise RuntimeError(self._error)
        finally:
            self._launching = False

    async def start_or_restart(
        self,
        model_key: str,
        launch_args: str | None = None,
        *,
        wait_timeout: float = 120.0,
    ) -> dict[str, Any]:
        async with self._lock:
            self.exe_path = _detect_llama_exe(self.settings)
            self.models_dir = _detect_models_dir(self.settings, self.exe_path)
            if not self.exe_path or not self.exe_path.is_file():
                self._status = "unavailable"
                self._error = (
                    "Не найден llama-server.exe. Укажите путь в .env (LLAMA_SERVER_EXE)."
                )
                raise RuntimeError(self._error)

            final_args_str = (
                launch_args.strip()
                if launch_args is not None
                else self.db.get_model_profiles().get(model_key, self.settings.llama_default_args)
            )
            # Проверяем существование файла и корректность аргументов до остановки текущей модели
            self._resolve_model_path(model_key)
            sanitize_extra_args(final_args_str)

            await self._launch_and_wait(model_key, final_args_str, wait_timeout)
            self.db.set_model_profile(model_key, final_args_str)
            self.db.set_app_state("last_llama_model", model_key)
            return await self.get_status()

    async def autostart(self) -> None:
        """Автоматически запускает llama-server при старте веб-приложения."""
        if not self.settings.llama_autostart or self.settings.llm_backend != "openai_compat":
            return
        self.exe_path = _detect_llama_exe(self.settings)
        self.models_dir = _detect_models_dir(self.settings, self.exe_path)
        if not self.exe_path:
            return

        # Если сервер уже поднят вручную — не мешаем ему
        healthy, code = await self._probe_health()
        if healthy or code == 503:
            self._status = "external"
            self._append_log(
                f"[manager] Обнаружен уже запущенный llama-server на порту {self.port}."
            )
            return

        models = self.list_models()
        if not models:
            self._status = "stopped"
            self._error = "В папке моделей не найдено ни одного файла .gguf."
            return

        last_model = self.db.get_app_state("last_llama_model")
        chosen = None
        if last_model and any(m["key"] == last_model for m in models):
            chosen = last_model
        else:
            # Пробуем совпадение с MODEL_NAME из .env
            env_name = self.settings.model_name.lower()
            for m in models:
                if env_name and env_name in m["filename"].lower():
                    chosen = m["key"]
                    break
            if not chosen:
                chosen = models[0]["key"]

        try:
            await self.start_or_restart(chosen)
        except Exception as exc:
            self._append_log(f"[manager] Ошибка автозапуска: {exc}")

    async def get_status(self) -> dict[str, Any]:
        self.exe_path = _detect_llama_exe(self.settings)
        self.models_dir = _detect_models_dir(self.settings, self.exe_path)

        if self._is_proc_alive():
            if self._launching:
                self._status = "starting"
            else:
                healthy, code = await self._probe_health()
                if healthy:
                    self._status = "running"
                elif code == 503:
                    self._status = "starting"
                elif self._status != "running":
                    self._status = "starting"
        else:
            if self._status in ("running", "starting"):
                self._status = "error" if self._error else "stopped"
            elif self.exe_path:
                healthy, _ = await self._probe_health()
                if healthy:
                    self._status = "external"
                elif self._status == "external":
                    self._status = "stopped"
            else:
                self._status = "unavailable"

        return {
            "available": self.exe_path is not None,
            "status": self._status,
            "managed": self._is_proc_alive(),
            "active_model": self._active_model,
            "active_args": self._active_args,
            "default_args": self.settings.llama_default_args,
            "exe_path": str(self.exe_path) if self.exe_path else "",
            "models_dir": str(self.models_dir) if self.models_dir else "",
            "port": self.port,
            "pid": self._proc.pid if self._is_proc_alive() and self._proc else None,
            "error": self._error,
            "logs": list(self._logs),
            "models": self.list_models(),
        }

    async def ensure_user_model(self, user_id: str) -> dict[str, Any]:
        """Гарантирует, что запущена единая текущая выбранная локальная модель (общая для всех пользователей)."""
        # Если локальная модель уже работает или запускается — не переключаем её при входе другого пользователя
        if self._is_proc_alive() and self._active_model and self._status in ("running", "starting"):
            return {"switched": False, "reason": "already_active", "llama": await self.get_status()}

        shared_model = self.db.get_app_state("last_llama_model") or ""
        if not shared_model:
            return {"switched": False, "reason": "no_preference", "llama": await self.get_status()}

        if not self.exe_path or not self.exe_path.is_file():
            return {"switched": False, "reason": "unavailable", "llama": await self.get_status()}

        models = self.list_models()
        if not any(m["key"] == shared_model for m in models):
            return {"switched": False, "reason": "missing_file", "llama": await self.get_status()}

        # Если сервер запущен вручную внешне — не трогаем
        st = await self.get_status()
        if st["status"] == "external":
            return {"switched": False, "reason": "external", "llama": st}

        # Запускаем общую выбранную модель в фоне, чтобы вход в аккаунт не зависал
        asyncio.create_task(self._switch_silently(shared_model))
        return {"switched": True, "target_model": shared_model, "llama": await self.get_status()}

    async def _switch_silently(self, model_key: str) -> None:
        try:
            await self.start_or_restart(model_key)
        except Exception as exc:
            self._append_log(f"[manager] Ошибка автопереключения на модель аккаунта ({model_key}): {exc}")
