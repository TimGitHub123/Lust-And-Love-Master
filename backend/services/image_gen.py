from __future__ import annotations

import asyncio
import base64
import json
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import time
import uuid
from collections import deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import httpx

from ..crypto import read_decrypted_file, write_encrypted_file


STYLE_PRESETS: dict[str, dict[str, str]] = {
    "cinematic_book": {
        "label": "Кинематографичная иллюстрация",
        "prompt_suffix": (
            "cinematic book illustration, rich atmospheric lighting, detailed character expressions, "
            "expressive brushwork, filmic color grading, high detail, masterpiece"
        ),
    },
    "anime_novel": {
        "label": "Визуальная новелла (аниме)",
        "prompt_suffix": (
            "high quality visual novel CG illustration, anime art style, expressive eyes, "
            "soft dramatic lighting, detailed background, clean lineart, vibrant colors"
        ),
    },
    "oil_painting": {
        "label": "Классическая живопись маслом",
        "prompt_suffix": (
            "classical romantic oil painting, rich chiaroscuro lighting, painterly brushstrokes, "
            "museum quality fine art illustration, dramatic shadows and warm highlights"
        ),
    },
    "photorealistic": {
        "label": "Кинокадр (фотореализм)",
        "prompt_suffix": (
            "cinematic film still, 35mm lens, shallow depth of field, natural skin texture, "
            "dramatic moody lighting, photorealistic, high detail"
        ),
    },
    "dark_fantasy": {
        "label": "Тёмное фэнтези",
        "prompt_suffix": (
            "dark fantasy digital painting, gothic atmosphere, moody volumetric fog, "
            "dramatic rim lighting, intricate clothing details, rich contrast"
        ),
    },
}

DEFAULT_COMFY_HOST = "127.0.0.1"
DEFAULT_COMFY_PORT = 8188

DEFAULT_SETTINGS: dict[str, Any] = {
    "enabled": False,
    "auto_generate_in_story": True,
    "comfyui_dir": "comfyui",
    "comfyui_host": DEFAULT_COMFY_HOST,
    "comfyui_port": DEFAULT_COMFY_PORT,
    "autostart_comfyui": True,
    "diffusion_model": "qwen_image_2.1_int8_convrot.safetensors",
    "text_encoder": "qwen3vl_8b_int8_convrot_heretic.safetensors",
    "vae_model": "qwen_image_2.1_vae_bf16.safetensors",
    "style_preset": "cinematic_book",
    "width": 1024,
    "height": 1024,
    "steps": 38,
    "cfg": 1.0,
    "auto_turn_cooldown": 3,
    # Аппаратная защита видеокарты
    "max_gpu_temp_c": 80,
    "cooldown_seconds": 45,
    "timeout_seconds": 0,
    "vram_swap_with_llama": True,
    "lowvram_mode": True,
}


def _clamp_int(val: Any, lo: int, hi: int, default: int) -> int:
    try:
        iv = int(val)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, iv))


def _clamp_float(val: Any, lo: float, hi: float, default: float) -> float:
    try:
        fv = float(val)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, fv))


class ImageGenManager:
    """
    Управляет локальной генерацией изображений через ComfyUI (Qwen-Image 2.1)
    с аппаратной защитой видеокарты:
    - контроль температуры GPU через nvidia-smi перед каждым запуском;
    - обязательная пауза охлаждения (cooldown) между генерациями;
    - глобальная блокировка GPU + автоматический VRAM-swap с llama-server;
    - выгрузка весов (/free) после каждого кадра и жёсткий таймаут (/interrupt).
    """

    def __init__(
        self,
        project_root: Path,
        data_dir: Path,
        llama_mgr: Any = None,
        gen_queue: Any = None,
    ) -> None:
        self.project_root = Path(project_root).resolve()
        self.data_dir = Path(data_dir).resolve()
        self.settings_path = self.data_dir / "image_gen_settings.json"
        self.images_root = self.data_dir / "story_images"
        self.images_root.mkdir(parents=True, exist_ok=True)
        self.llama_mgr = llama_mgr
        self.gen_queue = gen_queue

        self._settings: dict[str, Any] = dict(DEFAULT_SETTINGS)
        self._load_settings()

        self._gpu_lock = asyncio.Lock()
        self._proc_lock = asyncio.Lock()
        self._process: asyncio.subprocess.Process | None = None
        self._log_task: asyncio.Task[None] | None = None
        self._logs: deque[str] = deque(maxlen=120)
        self._status: str = "stopped"
        self._generating_image: bool = False
        self._last_error: str = ""
        self._last_gen_finished_ts: float = 0.0
        self._jobs: dict[tuple[str, int], dict[str, Any]] = {}
        self._cancel_events: dict[tuple[str, int], asyncio.Event] = {}
        self._active_job_key: tuple[str, int] | None = None
        self._last_swapped_llama_model: str | None = None

    def _base_url(self) -> str:
        host = str(self._settings.get("comfyui_host") or DEFAULT_COMFY_HOST)
        port = int(self._settings.get("comfyui_port") or DEFAULT_COMFY_PORT)
        return "http://" + host + ":" + str(port)

    # ---------- Persistence ----------

    def _load_settings(self) -> None:
        if not self.settings_path.exists():
            self._save_settings()
            return
        try:
            raw = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                merged = dict(DEFAULT_SETTINGS)
                merged.update(raw)
                self._settings = self._sanitize_settings(merged)
        except Exception:
            self._settings = dict(DEFAULT_SETTINGS)

    def _save_settings(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.settings_path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(self._settings, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp.replace(self.settings_path)

    def _sanitize_settings(self, data: dict[str, Any]) -> dict[str, Any]:
        out = dict(DEFAULT_SETTINGS)
        out["enabled"] = bool(data.get("enabled", False))
        out["auto_generate_in_story"] = bool(data.get("auto_generate_in_story", True))
        out["autostart_comfyui"] = bool(data.get("autostart_comfyui", True))
        out["vram_swap_with_llama"] = bool(data.get("vram_swap_with_llama", True))
        out["lowvram_mode"] = bool(data.get("lowvram_mode", True))

        comfy_dir = str(data.get("comfyui_dir") or "comfyui").strip()
        out["comfyui_dir"] = comfy_dir or "comfyui"

        host = str(data.get("comfyui_host") or DEFAULT_COMFY_HOST).strip()
        port = _clamp_int(data.get("comfyui_port"), 1024, 65535, DEFAULT_COMFY_PORT)
        raw_url = str(data.get("comfyui_url") or "").strip()
        if raw_url:
            parsed = urlparse(raw_url)
            if parsed.hostname in ("127.0.0.1", "localhost"):
                host = parsed.hostname
                if parsed.port:
                    port = _clamp_int(parsed.port, 1024, 65535, DEFAULT_COMFY_PORT)
        if host not in ("127.0.0.1", "localhost"):
            host = DEFAULT_COMFY_HOST
        out["comfyui_host"] = host
        out["comfyui_port"] = port

        out["diffusion_model"] = str(data.get("diffusion_model") or "").strip()[:260]
        out["text_encoder"] = str(data.get("text_encoder") or "").strip()[:260]
        out["vae_model"] = str(data.get("vae_model") or "").strip()[:260]

        preset = str(data.get("style_preset") or "cinematic_book").strip()
        out["style_preset"] = preset if preset in STYLE_PRESETS else "cinematic_book"

        w = _clamp_int(data.get("width"), 512, 1280, 1024)
        h = _clamp_int(data.get("height"), 512, 1280, 1024)
        out["width"] = (w // 16) * 16
        out["height"] = (h // 16) * 16

        out["steps"] = _clamp_int(data.get("steps"), 6, 50, 38)
        out["cfg"] = round(_clamp_float(data.get("cfg"), 1.0, 5.0, 1.0), 2)
        out["auto_turn_cooldown"] = _clamp_int(data.get("auto_turn_cooldown"), 1, 20, 3)

        out["max_gpu_temp_c"] = _clamp_int(data.get("max_gpu_temp_c"), 65, 88, 80)
        out["cooldown_seconds"] = _clamp_int(data.get("cooldown_seconds"), 10, 300, 45)
        raw_timeout = data.get("timeout_seconds")
        # Старый дефолт 360 сек мигрируем в 0 (без жёсткого лимита времени)
        if raw_timeout in (None, "", 360, "360"):
            out["timeout_seconds"] = 0
        else:
            out["timeout_seconds"] = _clamp_int(raw_timeout, 0, 7200, 0)
        return out

    @property
    def enabled(self) -> bool:
        return bool(self._settings.get("enabled", False))

    def is_auto_enabled(self) -> bool:
        return bool(self._settings.get("enabled", False)) and bool(
            self._settings.get("auto_generate_in_story", True)
        )

    def get_settings(self) -> dict[str, Any]:
        return dict(self._settings)

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        merged = dict(self._settings)
        for k, v in patch.items():
            if v is not None and (k in DEFAULT_SETTINGS or k == "comfyui_url"):
                merged[k] = v
        self._settings = self._sanitize_settings(merged)
        self._save_settings()
        return self.get_settings()

    # ---------- Paths & Model Scanning ----------

    def resolve_comfyui_dir(self) -> Path:
        raw = self._settings.get("comfyui_dir") or "comfyui"
        p = Path(raw)
        if not p.is_absolute():
            p = (self.project_root / p).resolve()
        return p

    def _resolve_comfyui_python(self, comfy_dir: Path) -> Path | None:
        candidates = [
            comfy_dir / ".venv" / "Scripts" / "python.exe",
            comfy_dir / ".venv" / "bin" / "python",
            self.project_root / ".venv" / "Scripts" / "python.exe",
            self.project_root / ".venv" / "bin" / "python",
        ]
        for c in candidates:
            if c.exists():
                return c
        return Path(sys.executable)

    def _scan_dir_files(self, folder: Path, exts: tuple[str, ...]) -> list[str]:
        if not folder.exists() or not folder.is_dir():
            return []
        found: list[str] = []
        for item in sorted(folder.rglob("*")):
            if item.is_file() and item.suffix.lower() in exts:
                if item.name.lower().startswith("mmproj"):
                    continue
                rel = item.relative_to(folder).as_posix()
                found.append(rel)
        return found

    @staticmethod
    def is_video_model_file(filename: str) -> bool:
        low = str(filename or "").lower()
        return any(
            m in low
            for m in (
                "wan2",
                "wan_2",
                "wan-",
                "ltxv",
                "ltx-",
                "hunyuan_video",
                "hunyuanvideo",
                "cogvideo",
                "mochi",
                "framepack",
                "skyreels",
                "t2v",
                "i2v",
                "ti2v",
            )
        )

    @staticmethod
    def is_video_text_encoder_file(filename: str) -> bool:
        low = str(filename or "").lower()
        return any(m in low for m in ("umt5", "t5xxl", "t5_xxl", "wan"))

    def scan_models(self, *, include_video: bool = False) -> dict[str, list[str]]:
        comfy_dir = self.resolve_comfyui_dir()
        models_root = comfy_dir / "models"
        diffusion = self._scan_dir_files(
            models_root / "diffusion_models", (".safetensors", ".gguf", ".ckpt")
        )
        if not diffusion:
            diffusion = self._scan_dir_files(
                models_root / "unet", (".safetensors", ".gguf")
            )
        text_encoders = self._scan_dir_files(
            models_root / "text_encoders", (".safetensors", ".gguf")
        )
        if not text_encoders:
            text_encoders = self._scan_dir_files(
                models_root / "clip", (".safetensors", ".gguf")
            )
        vaes = self._scan_dir_files(models_root / "vae", (".safetensors", ".pt"))

        if not include_video:
            photo_diff = [f for f in diffusion if not self.is_video_model_file(f)]
            photo_vaes = [f for f in vaes if not self.is_video_model_file(f)]
            photo_enc = [f for f in text_encoders if not self.is_video_text_encoder_file(f)]
            if photo_diff:
                diffusion = photo_diff
            if photo_vaes:
                vaes = photo_vaes
            if photo_enc:
                text_encoders = photo_enc

        return {
            "diffusion_models": diffusion,
            "text_encoders": text_encoders,
            "vaes": vaes,
        }

    # ---------- GPU Telemetry & Hardware Protection ----------

    async def get_gpu_telemetry(self) -> dict[str, Any]:
        if not shutil.which("nvidia-smi"):
            return {
                "available": False,
                "name": "",
                "temp_c": None,
                "vram_used_mb": None,
                "vram_total_mb": None,
                "utilization_pct": None,
                "power_w": None,
                "over_limit": False,
            }
        try:
            proc = await asyncio.create_subprocess_exec(
                "nvidia-smi",
                "--query-gpu=name,temperature.gpu,memory.used,memory.total,utilization.gpu,power.draw",
                "--format=csv,noheader,nounits",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=3.0)
            if proc.returncode != 0:
                raise RuntimeError("nvidia-smi non-zero")
            line = stdout.decode("utf-8", errors="ignore").strip().splitlines()[0]
            parts = [p.strip() for p in line.split(",")]
            temp_c = int(float(parts[1])) if len(parts) > 1 and parts[1] not in ("", "N/A", "[N/A]") else None
            vram_used = int(float(parts[2])) if len(parts) > 2 and parts[2] not in ("", "N/A", "[N/A]") else None
            vram_total = int(float(parts[3])) if len(parts) > 3 and parts[3] not in ("", "N/A", "[N/A]") else None
            util = int(float(parts[4])) if len(parts) > 4 and parts[4] not in ("", "N/A", "[N/A]") else None
            power_w = round(float(parts[5]), 1) if len(parts) > 5 and parts[5] not in ("", "N/A", "[N/A]") else None
            max_temp = int(self._settings.get("max_gpu_temp_c", 80))
            return {
                "available": True,
                "name": parts[0] if parts else "NVIDIA GPU",
                "temp_c": temp_c,
                "vram_used_mb": vram_used,
                "vram_total_mb": vram_total,
                "utilization_pct": util,
                "power_w": power_w,
                "over_limit": bool(temp_c is not None and temp_c >= max_temp),
            }
        except Exception:
            return {
                "available": False,
                "name": "",
                "temp_c": None,
                "vram_used_mb": None,
                "vram_total_mb": None,
                "utilization_pct": None,
                "power_w": None,
                "over_limit": False,
            }

    def cooldown_remaining(self) -> int:
        if self._last_gen_finished_ts <= 0:
            return 0
        cd = int(self._settings.get("cooldown_seconds", 45))
        elapsed = time.monotonic() - self._last_gen_finished_ts
        rem = int(round(cd - elapsed))
        return max(0, rem)

    # ---------- ComfyUI Process Lifecycle ----------

    async def is_api_reachable(self) -> bool:
        url = f"{self._base_url()}/system_stats"
        try:
            async with httpx.AsyncClient(timeout=2.0, trust_env=False) as client:
                r = await client.get(url)
                return r.status_code == 200
        except Exception:
            return False

    async def start(self) -> dict[str, Any]:
        async with self._proc_lock:
            if await self.is_api_reachable():
                self._status = "running"
                self._last_error = ""
                return await self.get_status()

            comfy_dir = self.resolve_comfyui_dir()
            main_py = comfy_dir / "main.py"
            if not main_py.exists():
                self._status = "error"
                self._last_error = (
                    f"ComfyUI не найден в {comfy_dir}. Запустите install.bat для автоматической установки."
                )
                raise RuntimeError(self._last_error)

            py_exe = self._resolve_comfyui_python(comfy_dir)
            if not py_exe or not py_exe.exists():
                self._status = "error"
                self._last_error = "Не найден Python для запуска ComfyUI."
                raise RuntimeError(self._last_error)

            port = str(self._settings.get("comfyui_port") or DEFAULT_COMFY_PORT)
            cmd = [
                str(py_exe),
                "-u",
                str(main_py),
                "--listen",
                "127.0.0.1",
                "--port",
                port,
                "--disable-auto-launch",
            ]
            if self._settings.get("lowvram_mode", True):
                cmd.append("--lowvram")

            self._status = "starting"
            self._last_error = ""
            self._logs.clear()
            self._logs.append(f"[comfyui] Запуск: {' '.join(cmd)}")

            creationflags = 0
            if os.name == "nt":
                creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

            env = os.environ.copy()
            env["PYTHONUNBUFFERED"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONUTF8"] = "1"
            env["NO_PROXY"] = "127.0.0.1,localhost"
            env["no_proxy"] = "127.0.0.1,localhost"

            self._process = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=str(comfy_dir),
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                creationflags=creationflags,
            )
            self._log_task = asyncio.create_task(self._read_logs(self._process))

            deadline = time.monotonic() + 150.0
            while time.monotonic() < deadline:
                if self._process.returncode is not None:
                    rc = self._process.returncode
                    if self._log_task and not self._log_task.done():
                        try:
                            await asyncio.wait_for(self._log_task, timeout=2.0)
                        except Exception:
                            pass
                    self._logs.append(f"[comfyui] Процесс завершился с кодом {rc}")
                    tail_err = ""
                    for ln in reversed(list(self._logs)):
                        if ln.startswith("[comfyui]"):
                            continue
                        tail_err = ln.strip()
                        if tail_err:
                            break
                    self._status = "error"
                    self._last_error = (
                        f"ComfyUI завершился при запуске (код {rc}): {tail_err}"
                        if tail_err
                        else f"ComfyUI неожиданно завершился при запуске (код {rc}). Проверьте лог."
                    )
                    raise RuntimeError(self._last_error)
                if await self.is_api_reachable():
                    self._status = "running"
                    return await self.get_status()
                await asyncio.sleep(0.8)

            tail_line = ""
            for ln in reversed(list(self._logs)):
                if ln.startswith("[comfyui]"):
                    continue
                tail_line = ln.strip()[:220]
                if tail_line:
                    break
            proc_to_kill = self._process
            self._process = None
            if proc_to_kill is not None and proc_to_kill.returncode is None:
                try:
                    proc_to_kill.terminate()
                    try:
                        await asyncio.wait_for(proc_to_kill.wait(), timeout=4.0)
                    except asyncio.TimeoutError:
                        proc_to_kill.kill()
                        await proc_to_kill.wait()
                except Exception:
                    pass
            self._status = "error"
            self._last_error = (
                f"Таймаут запуска ComfyUI (150 сек). Последняя строка лога: {tail_line}"
                if tail_line
                else "Таймаут запуска ComfyUI (150 сек). Проверьте лог в Настройках → Модели."
            )
            raise RuntimeError(self._last_error)

    async def _read_logs(self, proc: asyncio.subprocess.Process) -> None:
        if proc.stdout is None:
            return
        buf = ""
        step_line_re = re.compile(r"\d{1,3}\s*/\s*\d{1,3}\s*\[")
        try:
            while True:
                chunk = await proc.stdout.read(2048)
                if not chunk:
                    break
                buf += chunk.decode("utf-8", errors="replace")
                parts = re.split(r"[\r\n]+", buf)
                buf = parts.pop()
                for raw_line in parts:
                    text = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", raw_line).strip()
                    if not text:
                        continue
                    if self._logs and step_line_re.search(text) and step_line_re.search(self._logs[-1]):
                        self._logs[-1] = text
                    else:
                        self._logs.append(text)
            if buf.strip():
                tail = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", buf).strip()
                if tail:
                    self._logs.append(tail)
        except Exception:
            pass

    @staticmethod
    def _parse_ws_progress_message(
        msg: dict[str, Any],
        expected_prompt_id: str | None = None,
    ) -> tuple[int, int] | None:
        if not isinstance(msg, dict):
            return None
        mtype = msg.get("type")
        data = msg.get("data")
        if not isinstance(data, dict):
            return None
        msg_pid = str(data.get("prompt_id") or "").strip()
        if expected_prompt_id and msg_pid and msg_pid != expected_prompt_id:
            return None
        if mtype == "progress":
            try:
                val = int(data.get("value"))
                mx = int(data.get("max"))
            except (TypeError, ValueError):
                return None
            if 1 <= mx <= 500 and 0 <= val <= mx:
                return (val, mx)
            return None
        if mtype == "progress_state":
            nodes = data.get("nodes")
            if isinstance(nodes, dict):
                for node_info in nodes.values():
                    if not isinstance(node_info, dict):
                        continue
                    if node_info.get("state") not in ("running", "finished", None):
                        continue
                    try:
                        val = int(node_info.get("value"))
                        mx = int(node_info.get("max"))
                    except (TypeError, ValueError):
                        continue
                    if 2 <= mx <= 500 and 0 <= val <= mx:
                        return (val, mx)
        return None

    async def _watch_comfyui_ws_progress(
        self,
        client_id: str,
        expected_prompt_id_ref: list[str],
        on_step: Callable[[int, int], None],
        stop_event: asyncio.Event,
    ) -> None:
        parsed = urlparse(self._base_url())
        host = parsed.hostname or DEFAULT_COMFY_HOST
        port = parsed.port or (443 if parsed.scheme == "https" else DEFAULT_COMFY_PORT)
        reader: asyncio.StreamReader | None = None
        writer: asyncio.StreamWriter | None = None
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=5.0)
            ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
            req = (
                f"GET /ws?clientId={client_id} HTTP/1.1\r\n"
                f"Host: {host}:{port}\r\n"
                f"Upgrade: websocket\r\n"
                f"Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {ws_key}\r\n"
                f"Sec-WebSocket-Version: 13\r\n\r\n"
            )
            writer.write(req.encode("ascii"))
            await writer.drain()
            header_bytes = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5.0)
            first_line = header_bytes.split(b"\r\n", 1)[0]
            if b"101" not in first_line:
                return

            frag_buf = bytearray()
            frag_opcode = 0
            while not stop_event.is_set():
                try:
                    hdr = await asyncio.wait_for(reader.readexactly(2), timeout=0.6)
                except asyncio.TimeoutError:
                    continue
                b1, b2 = hdr[0], hdr[1]
                fin = bool(b1 & 0x80)
                opcode = b1 & 0x0F
                masked = bool(b2 & 0x80)
                length = b2 & 0x7F
                if length == 126:
                    ext = await asyncio.wait_for(reader.readexactly(2), timeout=3.0)
                    length = struct.unpack("!H", ext)[0]
                elif length == 127:
                    ext = await asyncio.wait_for(reader.readexactly(8), timeout=3.0)
                    length = struct.unpack("!Q", ext)[0]
                mask_key = await asyncio.wait_for(reader.readexactly(4), timeout=3.0) if masked else None
                if length > 16 * 1024 * 1024:
                    break
                payload = await asyncio.wait_for(reader.readexactly(length), timeout=5.0) if length else b""
                if mask_key:
                    payload = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))

                if opcode == 0x8:
                    break
                if opcode == 0x9:
                    # Pong (masked, client -> server)
                    m = os.urandom(4)
                    p_len = min(len(payload), 125)
                    p_data = bytes(payload[i] ^ m[i & 3] for i in range(p_len))
                    writer.write(bytes([0x8A, 0x80 | p_len]) + m + p_data)
                    await writer.drain()
                    continue
                if opcode == 0xA:
                    continue
                if opcode in (0x1, 0x2):
                    frag_opcode = opcode
                    frag_buf = bytearray(payload)
                elif opcode == 0x0:
                    frag_buf.extend(payload)
                else:
                    continue
                if not fin:
                    continue
                if frag_opcode == 0x1 and frag_buf:
                    try:
                        msg = json.loads(frag_buf.decode("utf-8", errors="replace"))
                    except Exception:
                        continue
                    exp_pid = expected_prompt_id_ref[0] if expected_prompt_id_ref else ""
                    parsed_step = self._parse_ws_progress_message(msg, exp_pid or None)
                    if parsed_step is not None:
                        on_step(parsed_step[0], parsed_step[1])
        except Exception:
            pass
        finally:
            if writer is not None:
                try:
                    writer.close()
                    await writer.wait_closed()
                except Exception:
                    pass

    async def stop(self, *, fast: bool = False) -> dict[str, Any]:
        async with self._proc_lock:
            if not fast:
                await self.free_vram()
            proc = self._process
            self._process = None
            if proc is not None and proc.returncode is None:
                try:
                    proc.terminate()
                    try:
                        await asyncio.wait_for(proc.wait(), timeout=2.0 if fast else 5.0)
                    except asyncio.TimeoutError:
                        proc.kill()
                        try:
                            await asyncio.wait_for(proc.wait(), timeout=2.0)
                        except asyncio.TimeoutError:
                            pass
                except Exception:
                    pass
            if self._log_task and not self._log_task.done():
                self._log_task.cancel()
            self._log_task = None
            self._status = "stopped"
            if fast:
                return {"status": "stopped"}
            return await self.get_status()

    async def free_vram(self) -> None:
        url = f"{self._base_url()}/free"
        try:
            async with httpx.AsyncClient(timeout=5.0, trust_env=False) as client:
                await client.post(url, json={"unload_models": True, "free_memory": True})
        except Exception:
            pass

    async def interrupt(self) -> None:
        url = f"{self._base_url()}/interrupt"
        try:
            async with httpx.AsyncClient(timeout=5.0, trust_env=False) as client:
                await client.post(url)
        except Exception:
            pass

    async def get_status(self) -> dict[str, Any]:
        comfy_dir = self.resolve_comfyui_dir()
        installed = (comfy_dir / "main.py").exists()
        reachable = await self.is_api_reachable()
        has_pending_image = any(
            v.get("status") == "pending" for v in self._jobs.values()
        )
        if self._generating_image or has_pending_image:
            status = "generating"
        elif reachable:
            status = "running"
        elif self._status == "starting":
            status = "starting"
        elif self._status == "error" and self._last_error:
            status = "error"
        else:
            status = "stopped"

        models = self.scan_models()
        gpu = await self.get_gpu_telemetry()
        return {
            "installed": installed,
            "comfyui_dir": str(comfy_dir),
            "status": status,
            "reachable": reachable,
            "error": self._last_error,
            "cooldown_remaining": self.cooldown_remaining(),
            "gpu": gpu,
            "models": models,
            "style_presets": [
                {"id": k, "label": v["label"]} for k, v in STYLE_PRESETS.items()
            ],
            "settings": self.get_settings(),
            "logs": list(self._logs)[-40:],
        }

    # ---------- ComfyUI Workflow for Qwen-Image 2.1 (Official & Heretic INT8 ConvRot) ----------

    def build_qwen_image_workflow(
        self,
        prompt: str,
        *,
        diffusion_model: str | None = None,
        text_encoder: str | None = None,
        vae_model: str | None = None,
        width: int | None = None,
        height: int | None = None,
        steps: int | None = None,
        cfg: float | None = None,
        denoise: float | None = None,
        seed: int | None = None,
        negative_prompt: str | None = None,
        sampler_name: str | None = None,
        batch_size: int = 1,
        ref_image_names: list[str] | None = None,
    ) -> dict[str, Any]:
        diff_name = (diffusion_model or self._settings.get("diffusion_model") or "").strip()
        enc_name = (text_encoder or self._settings.get("text_encoder") or "").strip()
        vae_name = (vae_model or self._settings.get("vae_model") or "").strip()

        if not diff_name or not enc_name or not vae_name:
            raise ValueError(
                "Не выбраны файлы модели (Diffusion, Text Encoder и VAE) в настройках ComfyUI."
            )

        w = max(256, min(1536, (int(width or self._settings.get("width", 1024)) // 32) * 32))
        h = max(256, min(1536, (int(height or self._settings.get("height", 1024)) // 32) * 32))
        st = _clamp_int(steps if steps is not None else self._settings.get("steps", 38), 1, 60, 38)
        if steps is None and "turbo" in diff_name.lower() and st > 12:
            st = 8
        cfg_val = _clamp_float(cfg if cfg is not None else self._settings.get("cfg", 1.0), 0.5, 15.0, 1.0)
        denoise_val = _clamp_float(denoise if denoise is not None else 1.0, 0.05, 1.0, 1.0)
        used_seed = int(seed if seed is not None else random.randint(1, 2**31 - 1))
        allowed_samplers = {"euler", "euler_ancestral", "dpmpp_2m", "dpmpp_2m_sde", "uni_pc", "res_multistep"}
        clean_sampler = str(sampler_name or "euler").strip().lower()
        if clean_sampler not in allowed_samplers:
            clean_sampler = "euler"
        neg_text = str(negative_prompt or "").strip()

        if enc_name.lower().endswith(".gguf"):
            clip_node = {
                "class_type": "CLIPLoaderGGUF",
                "inputs": {
                    "clip_name": enc_name,
                    "type": "qwen_image",
                },
            }
        else:
            clip_node = {
                "class_type": "CLIPLoader",
                "inputs": {
                    "clip_name": enc_name,
                    "type": "qwen_image",
                },
            }

        clean_refs = [str(n).strip() for n in (ref_image_names or []) if str(n).strip()][:4]
        is_i2i = bool(clean_refs)

        encode_inputs: dict[str, Any] = {
            "clip": ["2", 0],
            "prompt": prompt,
            "negative_prompt": neg_text,
            "resolution": max(w, h),
        }

        workflow: dict[str, Any] = {
            "1": {
                "class_type": "UNETLoader",
                "inputs": {
                    "unet_name": diff_name,
                    "weight_dtype": "default",
                },
            },
            "2": clip_node,
            "3": {
                "class_type": "VAELoader",
                "inputs": {
                    "vae_name": vae_name,
                },
            },
        }

        b_size = max(1, min(8, int(batch_size or 1)))
        if is_i2i:
            encode_inputs["vae"] = ["3", 0]
            for idx, ref_name in enumerate(clean_refs, start=1):
                node_id = str(10 + idx)
                workflow[node_id] = {
                    "class_type": "LoadImage",
                    "inputs": {
                        "image": ref_name,
                    },
                }
                encode_inputs[f"images.image_{idx}"] = [node_id, 0]
            if b_size > 1:
                workflow["6"] = {
                    "class_type": "RepeatLatentBatch",
                    "inputs": {
                        "samples": ["4", 2],
                        "amount": b_size,
                    },
                }
                latent_ref = ["6", 0]
            else:
                latent_ref = ["4", 2]
        else:
            workflow["6"] = {
                "class_type": "EmptyLatentImage",
                "inputs": {
                    "width": w,
                    "height": h,
                    "batch_size": b_size,
                },
            }
            latent_ref = ["6", 0]

        workflow["4"] = {
            "class_type": "TextEncodeQwenImage21",
            "inputs": encode_inputs,
        }
        workflow["7"] = {
            "class_type": "KSampler",
            "inputs": {
                "model": ["1", 0],
                "positive": ["4", 0],
                "negative": ["4", 1],
                "latent_image": latent_ref,
                "seed": used_seed,
                "steps": st,
                "cfg": cfg_val,
                "sampler_name": clean_sampler,
                "scheduler": "simple",
                "denoise": denoise_val,
            },
        }
        workflow["8"] = {
            "class_type": "VAEDecode",
            "inputs": {
                "samples": ["7", 0],
                "vae": ["3", 0],
            },
        }
        workflow["9"] = {
            "class_type": "PreviewImage",
            "inputs": {
                "images": ["8", 0],
            },
        }
        return workflow

    async def _upload_ref_image(
        self,
        client: httpx.AsyncClient,
        base_url: str,
        img_path: Path,
    ) -> str:
        ext = img_path.suffix.lower()
        mime_map = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
        }
        mime = mime_map.get(ext, "image/png")
        data = read_decrypted_file(img_path)
        resp = await client.post(
            f"{base_url}/upload/image",
            files={"image": (img_path.name, data, mime)},
            data={"overwrite": "true"},
        )
        if resp.status_code != 200:
            raise RuntimeError(
                f"Не удалось загрузить референс в ComfyUI ({resp.status_code}): {resp.text[:200]}"
            )
        payload = resp.json()
        name = str(payload.get("name") or img_path.name).strip()
        subfolder = str(payload.get("subfolder") or "").strip()
        return f"{subfolder}/{name}" if subfolder else name

    # ---------- Safe Generation Pipeline (VRAM Swap + Thermal Guard) ----------

    @asynccontextmanager
    async def generation_slot(
        self,
        label: str,
        emit: Callable[..., None],
        cancel_event: asyncio.Event | None,
        cancel_message: str,
    ) -> AsyncIterator[None]:
        """Удерживает общий слот ComfyUI от начала ожидания до конца рендера."""
        queue = self.gen_queue
        if queue is None:
            yield
            return

        acquired, waiter = queue.enqueue(label=label)
        try:
            if waiter is not None:
                emit("queued", "В очереди на видеокарту", 6, "Ожидание завершения предыдущей задачи…")
                if cancel_event is None:
                    await waiter.future
                else:
                    cancel_task = asyncio.create_task(cancel_event.wait())
                    try:
                        await asyncio.wait(
                            {waiter.future, cancel_task}, return_when=asyncio.FIRST_COMPLETED
                        )
                        if cancel_event.is_set():
                            raise RuntimeError(cancel_message)
                        waiter.future.result()
                    finally:
                        cancel_task.cancel()
                acquired = True
            yield
        finally:
            if acquired:
                queue.release()
            elif waiter is not None:
                # В том числе при отмене задачи в момент передачи слота.
                queue.cancel_waiter(waiter)

    async def generate_image(
        self,
        prompt: str,
        dest_path: Path,
        *,
        dest_paths: list[Path] | None = None,
        allow_when_disabled: bool = False,
        skip_cooldown: bool = False,
        ref_image_paths: list[Path] | None = None,
        width: int | None = None,
        height: int | None = None,
        steps: int | None = None,
        cfg: float | None = None,
        denoise: float | None = None,
        seed: int | None = None,
        negative_prompt: str | None = None,
        sampler_name: str | None = None,
        progress_cb: Callable[[dict[str, Any]], None] | None = None,
        cancel_event: asyncio.Event | None = None,
        job_key: tuple[str, int] | None = None,
    ) -> dict[str, Any]:
        if not self.enabled and not allow_when_disabled:
            raise RuntimeError("Генерация изображений выключена в настройках.")
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("Генерация отменена пользователем.")

        def _emit(
            stage: str,
            stage_label: str,
            progress: int,
            detail: str = "",
            *,
            step: int | None = None,
            total_steps: int | None = None,
            gpu_temp: int | None = None,
        ) -> None:
            if progress_cb is None:
                return
            try:
                progress_cb({
                    "stage": stage,
                    "stage_label": stage_label,
                    "progress": max(0, min(100, int(progress))),
                    "detail": detail,
                    "step": step,
                    "total_steps": total_steps,
                    "gpu_temp": gpu_temp,
                })
            except Exception:
                pass

        _emit("queued", "Подготовка очереди", 4, "Ожидание свободного слота видеокарты…")
        async with self.generation_slot(
            "генерацией изображения в ComfyUI", _emit, cancel_event, "Генерация отменена пользователем."
        ):
            return await self._generate_image_locked(
                prompt,
                dest_path,
                dest_paths=dest_paths,
                skip_cooldown=skip_cooldown,
                ref_image_paths=ref_image_paths,
                width=width,
                height=height,
                steps=steps,
                cfg=cfg,
                denoise=denoise,
                seed=seed,
                negative_prompt=negative_prompt,
                sampler_name=sampler_name,
                emit=_emit,
                cancel_event=cancel_event,
                job_key=job_key,
            )

    async def _generate_image_locked(
        self,
        prompt: str,
        dest_path: Path,
        *,
        dest_paths: list[Path] | None = None,
        skip_cooldown: bool = False,
        ref_image_paths: list[Path] | None = None,
        width: int | None = None,
        height: int | None = None,
        steps: int | None = None,
        cfg: float | None = None,
        denoise: float | None = None,
        seed: int | None = None,
        negative_prompt: str | None = None,
        sampler_name: str | None = None,
        emit: Callable[..., None] | None = None,
        cancel_event: asyncio.Event | None = None,
        job_key: tuple[str, int] | None = None,
    ) -> dict[str, Any]:
        def _emit(*args: Any, **kwargs: Any) -> None:
            if emit is not None:
                emit(*args, **kwargs)

        def _check_cancel() -> None:
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("Генерация отменена пользователем.")

        async with self._gpu_lock:
            _check_cancel()
            self._active_job_key = job_key
            _emit("gpu_check", "Термоконтроль GPU", 10, "Проверка температуры видеокарты и паузы охлаждения…")
            if not skip_cooldown:
                rem = self.cooldown_remaining()
                if rem > 0:
                    raise RuntimeError(
                        f"Защита видеокарты: подождите {rem} сек. до следующей генерации (охлаждение GPU)."
                    )

            gpu = await self.get_gpu_telemetry()
            cur_temp = int(gpu["temp_c"]) if (gpu.get("available") and gpu.get("temp_c") is not None) else None
            max_temp = int(self._settings.get("max_gpu_temp_c", 80))
            if cur_temp is not None:
                _emit(
                    "gpu_check",
                    "Термоконтроль GPU",
                    14,
                    f"Видеокарта в норме: {cur_temp}°C (лимит {max_temp}°C)",
                    gpu_temp=cur_temp,
                )
                if cur_temp >= max_temp:
                    raise RuntimeError(
                        f"Защита видеокарты: температура GPU {cur_temp}°C достигла лимита {max_temp}°C. Генерация отменена."
                    )

            prev_llama_model: str | None = None
            was_llama_running = False
            if self._settings.get("vram_swap_with_llama", True) and self.llama_mgr is not None:
                try:
                    llama_st = await self.llama_mgr.get_status()
                    if llama_st.get("status") in ("running", "starting") and llama_st.get("active_model"):
                        prev_llama_model = str(llama_st["active_model"])
                        self._last_swapped_llama_model = prev_llama_model
                        was_llama_running = True
                        _emit(
                            "vram_swap",
                            "Освобождение VRAM",
                            12,
                            "Временно останавливаю llama-server для освобождения видеопамяти…",
                            gpu_temp=cur_temp,
                        )
                        await self.llama_mgr.stop()
                        await asyncio.sleep(1.2)
                    elif self._last_swapped_llama_model:
                        prev_llama_model = self._last_swapped_llama_model
                        was_llama_running = True
                except Exception:
                    was_llama_running = False

            uploaded_refs: list[str] = []
            self._generating_image = True
            try:
                if not await self.is_api_reachable():
                    if self._settings.get("autostart_comfyui", True):
                        _emit(
                            "starting_comfyui",
                            "Запуск ComfyUI",
                            16,
                            "Поднимаю сервер ComfyUI и инициализирую CUDA…",
                            gpu_temp=cur_temp,
                        )
                        await self.start()
                    else:
                        raise RuntimeError(
                            "ComfyUI не запущен. Нажмите «Запустить ComfyUI» в разделе Настройки → Модели."
                        )

                target_paths = list(dest_paths) if dest_paths else [dest_path]
                b_size = max(1, min(8, len(target_paths)))
                target_paths = target_paths[:b_size]
                base_url = self._base_url()
                cfg_timeout = int(self._settings.get("timeout_seconds", 0) or 0)
                timeout_sec = (cfg_timeout + (b_size - 1) * 180) if cfg_timeout > 0 else 0
                cfg_steps = _clamp_int(steps if steps is not None else self._settings.get("steps", 38), 1, 60, 38)
                batch_tag = f" (батч ×{b_size})" if b_size > 1 else ""

                _emit(
                    "preparing",
                    "Подготовка графа",
                    20,
                    f"Загружаю референсы ({len(ref_image_paths)}) и собираю I2I-граф{batch_tag}…"
                    if ref_image_paths
                    else f"Собираю промпт и граф Qwen-Image 2.1{batch_tag}…",
                    total_steps=cfg_steps,
                    gpu_temp=cur_temp,
                )

                async with httpx.AsyncClient(timeout=30.0, trust_env=False) as client:
                    if ref_image_paths:
                        for ref_p in ref_image_paths[:4]:
                            if ref_p.exists():
                                uploaded_refs.append(await self._upload_ref_image(client, base_url, ref_p))
                    workflow = self.build_qwen_image_workflow(
                        prompt,
                        width=width,
                        height=height,
                        steps=steps,
                        cfg=cfg,
                        denoise=denoise,
                        seed=seed,
                        negative_prompt=negative_prompt,
                        sampler_name=sampler_name,
                        batch_size=b_size,
                        ref_image_names=uploaded_refs or None,
                    )
                    log_baseline = len(self._logs)
                    client_id = uuid.uuid4().hex
                    expected_prompt_id_ref: list[str] = [""]
                    ws_stop = asyncio.Event()
                    last_step = 0
                    last_total = cfg_steps
                    batch_prefix = f"Батч ×{b_size} · " if b_size > 1 else ""

                    def _emit_step_progress(s_cur: int, s_tot: int) -> None:
                        nonlocal last_step, last_total
                        last_step = s_cur
                        last_total = s_tot
                        temp_p = f" · GPU {cur_temp}°C" if cur_temp is not None else ""
                        pct_val = 22 + round(73 * min(1.0, s_cur / max(1, s_tot)))
                        _emit(
                            "rendering",
                            "Рендеринг батча" if b_size > 1 else "Рендеринг изображения",
                            pct_val,
                            f"{batch_prefix}Шаг {s_cur} из {s_tot}{temp_p}",
                            step=s_cur,
                            total_steps=s_tot,
                            gpu_temp=cur_temp,
                        )

                    ws_task = asyncio.create_task(
                        self._watch_comfyui_ws_progress(
                            client_id,
                            expected_prompt_id_ref,
                            _emit_step_progress,
                            ws_stop,
                        )
                    )
                    try:
                        resp = await client.post(
                            f"{base_url}/prompt",
                            json={"prompt": workflow, "client_id": client_id},
                        )
                        if resp.status_code != 200:
                            raise RuntimeError(
                                f"ComfyUI отклонил задачу ({resp.status_code}): {resp.text[:300]}"
                            )
                        payload = resp.json()
                        prompt_id = str(payload.get("prompt_id") or "").strip()
                        if not prompt_id:
                            raise RuntimeError("ComfyUI не вернул prompt_id.")
                        expected_prompt_id_ref[0] = prompt_id

                        _emit(
                            "rendering",
                            "Загрузка модели в VRAM",
                            22,
                            f"Загружаю веса Qwen-Image 2.1 и текстовый энкодер{batch_tag}…",
                            step=0,
                            total_steps=cfg_steps,
                            gpu_temp=cur_temp,
                        )

                        deadline = (time.monotonic() + float(timeout_sec)) if timeout_sec > 0 else None
                        images_info: list[dict[str, Any]] = []
                        step_re = re.compile(r"(?:^|\|\s*)(\d{1,3})\s*/\s*(\d{1,3})\s*\[")
                        poll_iter = 0
                        missing_queue_checks = 0
                        while deadline is None or time.monotonic() < deadline:
                            if cancel_event is not None and cancel_event.is_set():
                                await self.interrupt()
                                raise RuntimeError("Генерация отменена пользователем.")
                            await asyncio.sleep(0.8)
                            if cancel_event is not None and cancel_event.is_set():
                                await self.interrupt()
                                raise RuntimeError("Генерация отменена пользователем.")
                            poll_iter += 1
                            if self._process is not None and self._process.returncode is not None:
                                raise RuntimeError(
                                    f"Процесс ComfyUI неожиданно завершился во время рендера (код {self._process.returncode})."
                                )
                            cur_logs = list(self._logs)
                            scan_start = max(0, min(log_baseline, len(cur_logs)) - 1)
                            for ln in cur_logs[scan_start:]:
                                m_step = step_re.search(ln)
                                if m_step:
                                    s_cur = int(m_step.group(1))
                                    s_tot = int(m_step.group(2))
                                    if 1 <= s_tot <= 200 and 0 <= s_cur <= s_tot:
                                        if s_tot == cfg_steps or s_cur >= last_step:
                                            last_step = s_cur
                                            last_total = s_tot
                            log_baseline = len(cur_logs)

                            hist_r = await client.get(f"{base_url}/history/{prompt_id}")
                            if hist_r.status_code == 200:
                                hist = hist_r.json()
                                if prompt_id in hist:
                                    item = hist[prompt_id]
                                    status_obj = item.get("status") or {}
                                    if status_obj.get("status_str") == "error":
                                        err_detail = ""
                                        for m_item in (status_obj.get("messages") or []):
                                            if isinstance(m_item, list) and len(m_item) >= 2 and m_item[0] == "execution_error" and isinstance(m_item[1], dict):
                                                err_detail = str(m_item[1].get("exception_message") or "").strip()
                                                if err_detail:
                                                    break
                                        raise RuntimeError(
                                            f"Ошибка ComfyUI во время рендера: {err_detail[:240]}"
                                            if err_detail
                                            else "ComfyUI сообщил об ошибке во время рендера."
                                        )
                                    outputs = item.get("outputs") or {}
                                    for node_out in outputs.values():
                                        imgs = node_out.get("images") or []
                                        if imgs:
                                            images_info = list(imgs)
                                            break
                                    if images_info:
                                        break
                            if poll_iter >= 6 and poll_iter % 6 == 0:
                                try:
                                    q_r = await client.get(f"{base_url}/queue")
                                    if q_r.status_code == 200:
                                        q_data = q_r.json() or {}
                                        in_running = any(
                                            isinstance(x, list) and len(x) > 1 and str(x[1]) == prompt_id
                                            for x in (q_data.get("queue_running") or [])
                                        )
                                        in_pending = any(
                                            isinstance(x, list) and len(x) > 1 and str(x[1]) == prompt_id
                                            for x in (q_data.get("queue_pending") or [])
                                        )
                                        if not in_running and not in_pending:
                                            missing_queue_checks += 1
                                            if missing_queue_checks >= 3:
                                                raise RuntimeError(
                                                    "Задача генерации была прервана или исчезла из очереди ComfyUI."
                                                )
                                        else:
                                            missing_queue_checks = 0
                                except RuntimeError:
                                    raise
                                except Exception:
                                    pass
                            mid_gpu = await self.get_gpu_telemetry()
                            if mid_gpu.get("available") and mid_gpu.get("temp_c") is not None:
                                cur_temp = int(mid_gpu["temp_c"])
                                if cur_temp >= min(92, max_temp + 6):
                                    await self.interrupt()
                                    raise RuntimeError(
                                        f"Аварийная остановка рендера: температура GPU достигла {cur_temp}°C."
                                    )

                            temp_part = f" · GPU {cur_temp}°C" if cur_temp is not None else ""
                            if last_step > 0 and last_total > 0:
                                _emit_step_progress(last_step, last_total)
                            else:
                                _emit(
                                    "rendering",
                                    "Загрузка модели и кодирование",
                                    22,
                                    f"{batch_prefix}Подготовка латента и сэмплера ({last_total} шагов){temp_part}",
                                    step=0,
                                    total_steps=last_total,
                                    gpu_temp=cur_temp,
                                )
                    finally:
                        ws_stop.set()
                        ws_task.cancel()
                        try:
                            await ws_task
                        except BaseException:
                            pass

                    if not images_info:
                        await self.interrupt()
                        raise RuntimeError(
                            f"Превышен таймаут генерации ({timeout_sec} сек.). Задача прервана для защиты GPU."
                        )

                    _emit(
                        "downloading",
                        "Сохранение результата",
                        94,
                        f"Декодирование VAE завершено, сохраняю {len(images_info)} изображений…"
                        if len(images_info) > 1
                        else "Декодирование VAE завершено, сохраняю изображение…",
                        step=last_total,
                        total_steps=last_total,
                        gpu_temp=cur_temp,
                    )
                    saved_paths: list[Path] = []
                    total_raw_bytes = 0
                    comfy_dir = self.resolve_comfyui_dir()
                    for idx, img_meta in enumerate(images_info[: len(target_paths)]):
                        img_type = img_meta.get("type", "temp")
                        subfolder = img_meta.get("subfolder", "")
                        fname = img_meta["filename"]
                        params = {
                            "filename": fname,
                            "subfolder": subfolder,
                            "type": img_type,
                        }
                        img_r = await client.get(f"{base_url}/view", params=params)
                        if img_r.status_code != 200 or not img_r.content:
                            raise RuntimeError("Не удалось получить готовое изображение от ComfyUI.")
                        t_path = target_paths[idx]
                        total_raw_bytes += write_encrypted_file(t_path, img_r.content)
                        saved_paths.append(t_path)
                        self._cleanup_comfy_file(comfy_dir, img_type, subfolder, fname)

                    if not saved_paths:
                        raise RuntimeError("ComfyUI не вернул готовых изображений.")

                self._last_error = ""
                return {
                    "ok": True,
                    "path": str(saved_paths[0]),
                    "paths": [str(p) for p in saved_paths],
                    "count": len(saved_paths),
                    "prompt": prompt,
                    "mode": "i2i" if uploaded_refs else "t2i",
                    "bytes": total_raw_bytes,
                }
            except Exception as exc:
                self._last_error = str(exc)
                raise
            finally:
                self._generating_image = False
                if uploaded_refs:
                    try:
                        comfy_dir_clean = self.resolve_comfyui_dir()
                        for u_ref in uploaded_refs:
                            if "/" in u_ref:
                                sub, fn = u_ref.rsplit("/", 1)
                            else:
                                sub, fn = "", u_ref
                            self._cleanup_comfy_file(comfy_dir_clean, "input", sub, fn)
                    except Exception:
                        pass
                try:
                    await self.free_vram()
                except Exception:
                    pass
                if self._settings.get("vram_swap_with_llama", True) and self._process is not None:
                    try:
                        await self.stop()
                    except Exception:
                        pass
                self._last_gen_finished_ts = time.monotonic()
                if was_llama_running and prev_llama_model and self.llama_mgr is not None:
                    _emit(
                        "restoring",
                        "Восстановление локальной LLM",
                        97,
                        "Освобождаю VRAM и возвращаю llama-server…",
                        gpu_temp=cur_temp,
                    )
                    try:
                        await asyncio.sleep(0.8)
                        await self.llama_mgr.start_or_restart(prev_llama_model)
                        self._last_swapped_llama_model = None
                    except Exception as restore_exc:
                        self._logs.append(f"[vram-swap] Не удалось перезапустить llama-server: {restore_exc}")

    @staticmethod
    def _cleanup_comfy_file(comfy_dir: Path, folder_type: str, subfolder: str, filename: str) -> None:
        """Безопасно удаляет временный файл ComfyUI из temp/, output/ или input/."""
        if folder_type not in ("temp", "output", "input") or not filename:
            return
        try:
            base = (comfy_dir / folder_type).resolve()
            target = (base / subfolder / Path(filename).name).resolve() if subfolder else (base / Path(filename).name).resolve()
            if base in target.parents and target.is_file():
                target.unlink(missing_ok=True)
        except Exception:
            pass

    # ---------- Background Message Jobs ----------

    def get_job(self, chat_id: str, message_id: int) -> dict[str, Any]:
        return dict(self._jobs.get((str(chat_id), int(message_id))) or {"status": "idle"})

    def set_job(self, chat_id: str, message_id: int, payload: dict[str, Any]) -> None:
        key = (str(chat_id), int(message_id))
        data = dict(payload)
        if data.get("status") == "pending" and "started_at" not in data:
            prev = self._jobs.get(key) or {}
            data["started_at"] = prev.get("started_at") or time.time()
        self._jobs[key] = data

    def update_job(self, chat_id: str, message_id: int, patch: dict[str, Any]) -> None:
        key = (str(chat_id), int(message_id))
        cur = dict(self._jobs.get(key) or {})
        cur.update(patch)
        self._jobs[key] = cur

    def list_pending_jobs(self, chat_id: str) -> list[dict[str, Any]]:
        cid = str(chat_id)
        out: list[dict[str, Any]] = []
        for (k_cid, k_mid), val in self._jobs.items():
            if k_cid == cid and val.get("status") == "pending":
                out.append({**val, "message_id": k_mid})
        return out

    def pending_jobs_count(self, chat_id: str) -> int:
        cid = str(chat_id)
        return sum(
            1
            for (k_cid, _), val in self._jobs.items()
            if k_cid == cid and val.get("status") == "pending"
        )

    def has_pending_jobs(self, chat_id: str) -> bool:
        return self.pending_jobs_count(chat_id) > 0

    def register_cancel_event(self, chat_id: str, message_id: int) -> asyncio.Event:
        ev = asyncio.Event()
        self._cancel_events[(str(chat_id), int(message_id))] = ev
        return ev

    def clear_cancel_event(self, chat_id: str, message_id: int) -> None:
        key = (str(chat_id), int(message_id))
        self._cancel_events.pop(key, None)
        if self._active_job_key == key:
            self._active_job_key = None

    async def cancel_chat_jobs(self, chat_id: str) -> list[int]:
        cid = str(chat_id)
        cancelled_ids: list[int] = []
        for (k_cid, k_mid), ev in list(self._cancel_events.items()):
            if k_cid == cid:
                ev.set()
                cancelled_ids.append(k_mid)
        if self._active_job_key is not None and self._active_job_key[0] == cid:
            await self.interrupt()
        return cancelled_ids
