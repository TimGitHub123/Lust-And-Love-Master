from __future__ import annotations

import asyncio
import json
import random
import re
import time
import uuid
from pathlib import Path
from typing import Any, Callable

import httpx

from ..crypto import write_encrypted_file
from .image_gen import ImageGenManager, _clamp_float, _clamp_int

VIDEO_MODEL_FAMILIES: dict[str, dict[str, Any]] = {
    "wan22_5b": {
        "label": "Wan 2.2 TI2V-5B (T2V + I2V, рекомендуется)",
        "short_label": "Wan 2.2 5B",
        "description": "Единая модель для Text-to-Video и Image-to-Video. Оптимальный баланс качества и скорости для 8 ГБ VRAM (--lowvram).",
        "align": 32,
        "default_steps": 20,
        "default_cfg": 5.0,
        "default_shift": 5.0,
        "fast_steps": 4,
        "fast_cfg": 1.0,
        "fast_shift": 5.0,
        "default_width": 832,
        "default_height": 480,
        "default_fps": 16,
        "default_duration_sec": 3.0,
        "max_frames": 121,
    },
    "wan21_1_3b": {
        "label": "Wan 2.1 1.3B (быстрее, легче)",
        "short_label": "Wan 2.1 1.3B",
        "description": "Компактная модель с низким потреблением VRAM и ОЗУ. Подходит для быстрых черновиков и коротких клипов.",
        "align": 16,
        "default_steps": 20,
        "default_cfg": 6.0,
        "default_shift": 8.0,
        "fast_steps": 4,
        "fast_cfg": 1.0,
        "fast_shift": 8.0,
        "default_width": 832,
        "default_height": 480,
        "default_fps": 16,
        "default_duration_sec": 3.0,
        "max_frames": 81,
    },
}


def is_distilled_video_lora(lora_name: str) -> bool:
    low = str(lora_name or "").lower()
    return any(k in low for k in ("fastwan", "dmd", "self_forcing", "lightning", "causvid", "turbo", "4step", "lcm"))

VIDEO_DEFAULT_SETTINGS: dict[str, Any] = {
    "enabled": False,
    "model_family": "wan22_5b",
    "diffusion_model": "",
    "text_encoder": "",
    "vae_model": "",
    "lora_name": "",
    "lora_strength": 1.0,
    "width": 832,
    "height": 480,
    "duration_sec": 3.0,
    "fps": 16,
    "steps": 20,
    "cfg": 5.0,
    "shift": 5.0,
    "negative_prompt": (
        "blurry, low quality, distorted anatomy, deformed, static, watermark, text, artifacts"
    ),
}


def snap_wan_frames(duration_sec: float, fps: int, max_frames: int = 121) -> int:
    """Переводит длительность (сек) и FPS в число кадров формата Wan: 4*n + 1."""
    safe_dur = max(0.2, float(duration_sec or 3.0))
    safe_fps = max(1, int(fps or 16))
    safe_max = max(5, int(max_frames or 121))
    # Приводим верхнюю границу вниз до 4*n + 1
    safe_max = ((safe_max - 1) // 4) * 4 + 1
    raw = max(5, int(round(safe_dur * safe_fps)))
    snapped = ((raw - 1 + 2) // 4) * 4 + 1
    return max(5, min(safe_max, snapped))


def _align_dim(val: Any, align: int, default: int, lo: int = 256, hi: int = 1280) -> int:
    clamped = _clamp_int(val, lo, hi, default)
    aligned = (clamped // align) * align
    return max(lo, aligned)


class VideoGenManager:
    """
    Управляет локальной генерацией видео через ComfyUI (Wan 2.2 TI2V-5B и Wan 2.1 1.3B).
    Переиспользует процесс ComfyUI, очередь gen_queue, блокировку _gpu_lock,
    автоматический VRAM-swap с llama-server и термозащиту GPU из ImageGenManager.
    """

    def __init__(
        self,
        image_gen_mgr: ImageGenManager,
        data_dir: Path,
    ) -> None:
        self.image_gen_mgr = image_gen_mgr
        self.data_dir = Path(data_dir).resolve()
        self.settings_path = self.data_dir / "video_gen_settings.json"
        self.videos_root = self.data_dir / "story_videos"
        self.videos_root.mkdir(parents=True, exist_ok=True)

        self._settings: dict[str, Any] = dict(VIDEO_DEFAULT_SETTINGS)
        self._load_settings()

        self._generating_video: bool = False
        self._last_error: str = ""
        self._jobs: dict[tuple[str, int], dict[str, Any]] = {}
        self._cancel_events: dict[tuple[str, int], asyncio.Event] = {}
        self._active_job_key: tuple[str, int] | None = None

    # ---------- Persistence ----------

    def _load_settings(self) -> None:
        if not self.settings_path.exists():
            self._save_settings()
            return
        try:
            raw = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                merged = dict(VIDEO_DEFAULT_SETTINGS)
                merged.update(raw)
                self._settings = self._sanitize_settings(merged)
        except Exception:
            self._settings = dict(VIDEO_DEFAULT_SETTINGS)

    def _save_settings(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.settings_path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(self._settings, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp.replace(self.settings_path)

    def _sanitize_settings(self, data: dict[str, Any]) -> dict[str, Any]:
        out = dict(VIDEO_DEFAULT_SETTINGS)
        out["enabled"] = bool(data.get("enabled", False))
        fam = str(data.get("model_family") or "wan22_5b").strip()
        if fam not in VIDEO_MODEL_FAMILIES:
            fam = "wan22_5b"
        out["model_family"] = fam
        align = int(VIDEO_MODEL_FAMILIES[fam]["align"])

        out["diffusion_model"] = str(data.get("diffusion_model") or "").strip()[:260]
        out["text_encoder"] = str(data.get("text_encoder") or "").strip()[:260]
        out["vae_model"] = str(data.get("vae_model") or "").strip()[:260]
        out["lora_name"] = str(data.get("lora_name") or "").strip()[:260]
        out["lora_strength"] = round(_clamp_float(data.get("lora_strength"), 0.0, 2.0, 1.0), 2)

        out["width"] = _align_dim(data.get("width"), align, 832)
        out["height"] = _align_dim(data.get("height"), align, 480)
        out["duration_sec"] = round(_clamp_float(data.get("duration_sec"), 1.0, 8.0, 3.0), 1)
        out["fps"] = _clamp_int(data.get("fps"), 8, 30, 16)
        out["steps"] = _clamp_int(data.get("steps"), 1, 60, 20)
        out["cfg"] = round(_clamp_float(data.get("cfg"), 1.0, 12.0, 5.0), 2)
        out["shift"] = round(_clamp_float(data.get("shift"), 1.0, 12.0, 5.0), 2)
        out["negative_prompt"] = str(
            data.get("negative_prompt")
            if data.get("negative_prompt") is not None
            else VIDEO_DEFAULT_SETTINGS["negative_prompt"]
        ).strip()[:1200]
        return out

    @property
    def enabled(self) -> bool:
        return bool(self._settings.get("enabled", False))

    def get_settings(self) -> dict[str, Any]:
        return dict(self._settings)

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        merged = dict(self._settings)
        for k, v in patch.items():
            if v is not None and k in VIDEO_DEFAULT_SETTINGS:
                merged[k] = v
        self._settings = self._sanitize_settings(merged)
        self._save_settings()
        return self.get_settings()

    # ---------- Model Scanning ----------

    def scan_models(self) -> dict[str, list[str]]:
        base = self.image_gen_mgr.scan_models(include_video=True)
        comfy_dir = self.image_gen_mgr.resolve_comfyui_dir()
        loras = self.image_gen_mgr._scan_dir_files(
            comfy_dir / "models" / "loras",
            (".safetensors", ".gguf", ".ckpt", ".pt"),
        )
        all_diff = list(base.get("diffusion_models") or [])
        all_enc = list(base.get("text_encoders") or [])
        all_vaes = list(base.get("vaes") or [])
        vid_diff = [f for f in all_diff if self.image_gen_mgr.is_video_model_file(f)]
        vid_enc = [f for f in all_enc if self.image_gen_mgr.is_video_text_encoder_file(f)]
        vid_vaes = [f for f in all_vaes if self.image_gen_mgr.is_video_model_file(f)]
        return {
            "diffusion_models": vid_diff or all_diff,
            "text_encoders": vid_enc or all_enc,
            "vaes": vid_vaes or all_vaes,
            "loras": loras,
        }

    @staticmethod
    def _matches_family(filename: str, fam: str) -> bool:
        low = str(filename or "").lower()
        if fam == "wan22_5b":
            return any(k in low for k in ("wan2.2", "wan2_2", "wan_2.2", "ti2v", "5b"))
        if fam == "wan21_1_3b":
            return any(k in low for k in ("wan2.1", "wan2_1", "wan_2.1", "1.3b", "1_3b"))
        return "wan" in low

    def _suggest_model_defaults(
        self, models: dict[str, list[str]], model_family: str | None = None
    ) -> dict[str, str]:
        """Подбирает оптимальные Wan-файлы под выбранное семейство (Wan 2.2 5B или Wan 2.1 1.3B)."""
        fam = str(model_family or self._settings.get("model_family") or "wan22_5b").strip()
        suggestions = {"diffusion_model": "", "text_encoder": "", "vae_model": "", "lora_name": ""}
        diffs = models.get("diffusion_models") or []
        for fn in diffs:
            if self._matches_family(fn, fam):
                suggestions["diffusion_model"] = fn
                break
        if not suggestions["diffusion_model"]:
            for fn in diffs:
                if "wan" in fn.lower():
                    suggestions["diffusion_model"] = fn
                    break
        for fn in models.get("text_encoders") or []:
            low = fn.lower()
            if "umt5" in low or "t5" in low:
                suggestions["text_encoder"] = fn
                break
        vaes = models.get("vaes") or []
        for fn in vaes:
            if self._matches_family(fn, fam):
                suggestions["vae_model"] = fn
                break
        if not suggestions["vae_model"]:
            for fn in vaes:
                if "wan" in fn.lower():
                    suggestions["vae_model"] = fn
                    break
        for fn in models.get("loras") or []:
            if self._matches_family(fn, fam) and is_distilled_video_lora(fn):
                suggestions["lora_name"] = fn
                break
        return suggestions

    def _effective_model_names(self, model_family: str | None = None) -> tuple[str, str, str]:
        fam = str(model_family or self._settings.get("model_family") or "wan22_5b").strip()
        models = self.scan_models()
        sug = self._suggest_model_defaults(models, fam)
        saved_diff = str(self._settings.get("diffusion_model") or "").strip()
        saved_enc = str(self._settings.get("text_encoder") or "").strip()
        saved_vae = str(self._settings.get("vae_model") or "").strip()
        # Если в чате выбрано другое семейство (например, Wan 2.1 вместо Wan 2.2), подбираем совместимые модель и VAE
        if saved_diff and not self._matches_family(saved_diff, fam) and sug["diffusion_model"]:
            diff = sug["diffusion_model"]
        else:
            diff = saved_diff or sug["diffusion_model"]
        enc = saved_enc or sug["text_encoder"]
        if saved_vae and not self._matches_family(saved_vae, fam) and sug["vae_model"]:
            vae = sug["vae_model"]
        else:
            vae = saved_vae or sug["vae_model"]
        return diff, enc, vae

    async def get_status(self) -> dict[str, Any]:
        models = self.scan_models()
        sug = self._suggest_model_defaults(models)
        img_status = await self.image_gen_mgr.get_status()
        comfy_dir = self.image_gen_mgr.resolve_comfyui_dir()
        active_jobs = sum(
            1 for v in self._jobs.values() if v.get("status") == "pending"
        )
        img_raw_status = img_status.get("status", "stopped")
        if self._generating_video or active_jobs > 0:
            comfy_video_status = "generating"
        elif img_raw_status == "generating":
            comfy_video_status = "running" if img_status.get("reachable") else "stopped"
        else:
            comfy_video_status = img_raw_status
        return {
            "enabled": self.enabled,
            "settings": self.get_settings(),
            "suggested_models": sug,
            "models": models,
            "model_families": VIDEO_MODEL_FAMILIES,
            "comfyui": {
                "installed": bool(img_status.get("installed", False)),
                "status": comfy_video_status,
                "autostart_comfyui": bool((img_status.get("settings") or {}).get("autostart_comfyui", True)),
                "url": img_status.get("url", ""),
                "comfyui_dir": str(comfy_dir),
                "loras_dir": str(comfy_dir / "models" / "loras"),
                "logs": img_status.get("logs") or [],
            },
            "logs": img_status.get("logs") or [],
            "gpu": img_status.get("gpu") or {"available": False},
            "cooldown_remaining": self.image_gen_mgr.cooldown_remaining(),
            "last_error": self._last_error,
            "active_jobs": active_jobs,
        }

    # ---------- Parameter Resolution & Workflow Builder ----------

    def resolve_params(self, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
        ov = overrides or {}
        fam = str(ov.get("model_family") or self._settings.get("model_family") or "wan22_5b").strip()
        if fam not in VIDEO_MODEL_FAMILIES:
            fam = "wan22_5b"
        meta = VIDEO_MODEL_FAMILIES[fam]
        align = int(meta["align"])
        max_frames = int(meta["max_frames"])

        width = _align_dim(
            ov.get("width") if ov.get("width") is not None else self._settings.get("width"),
            align,
            int(meta["default_width"]),
        )
        height = _align_dim(
            ov.get("height") if ov.get("height") is not None else self._settings.get("height"),
            align,
            int(meta["default_height"]),
        )
        duration_sec = round(
            _clamp_float(
                ov.get("duration_sec") if ov.get("duration_sec") is not None else self._settings.get("duration_sec"),
                1.0,
                8.0,
                float(meta["default_duration_sec"]),
            ),
            1,
        )
        fps = _clamp_int(
            ov.get("fps") if ov.get("fps") is not None else self._settings.get("fps"),
            8,
            30,
            int(meta["default_fps"]),
        )
        frames = snap_wan_frames(duration_sec, fps, max_frames=max_frames)
        steps = _clamp_int(
            ov.get("steps") if ov.get("steps") is not None else self._settings.get("steps"),
            1,
            60,
            int(meta["default_steps"]),
        )
        cfg = round(
            _clamp_float(
                ov.get("cfg") if ov.get("cfg") is not None else self._settings.get("cfg"),
                1.0,
                12.0,
                float(meta["default_cfg"]),
            ),
            2,
        )
        shift = round(
            _clamp_float(
                ov.get("shift") if ov.get("shift") is not None else self._settings.get("shift"),
                1.0,
                12.0,
                float(meta["default_shift"]),
            ),
            2,
        )
        raw_seed = ov.get("seed")
        used_seed = int(raw_seed) if raw_seed is not None else random.randint(1, 2147483646)
        neg = str(
            ov.get("negative_prompt")
            if ov.get("negative_prompt") is not None
            else self._settings.get("negative_prompt") or ""
        ).strip()[:1200]
        lora_name = str(
            ov.get("lora_name")
            if ov.get("lora_name") is not None
            else self._settings.get("lora_name") or ""
        ).strip()[:260]
        # Не применяем несовместимую LoRA другого семейства (например, Wan 2.2 LoRA к Wan 2.1)
        if lora_name and not self._matches_family(lora_name, fam):
            other_fam = "wan21_1_3b" if fam == "wan22_5b" else "wan22_5b"
            if self._matches_family(lora_name, other_fam):
                models = self.scan_models()
                lora_name = self._suggest_model_defaults(models, fam).get("lora_name", "")
        lora_strength = round(
            _clamp_float(
                ov.get("lora_strength")
                if ov.get("lora_strength") is not None
                else self._settings.get("lora_strength"),
                0.0,
                2.0,
                1.0,
            ),
            2,
        )
        distilled = is_distilled_video_lora(lora_name)
        # Защита от «поплывшего» видео: дистиллированные 4-шаговые LoRA (FastWan / DMD / Lightning)
        # нельзя запускать с базовыми 20 шагами и CFG 5–6 — приводим к оптимальным 4 шагам и CFG 1.0
        if distilled and steps >= 12 and cfg >= 3.0:
            steps = int(meta.get("fast_steps", 4))
            cfg = float(meta.get("fast_cfg", 1.0))
            shift = float(meta.get("fast_shift", shift))
        return {
            "model_family": fam,
            "width": width,
            "height": height,
            "duration_sec": duration_sec,
            "fps": fps,
            "frames": frames,
            "steps": steps,
            "cfg": cfg,
            "shift": shift,
            "seed": used_seed,
            "negative_prompt": neg,
            "lora_name": lora_name,
            "lora_strength": lora_strength,
            "sampler_name": "euler" if distilled else "uni_pc",
        }

    def build_wan_workflow(
        self,
        prompt: str,
        *,
        ref_image_name: str | None = None,
        model_family: str | None = None,
        diffusion_model: str | None = None,
        text_encoder: str | None = None,
        vae_model: str | None = None,
        width: int | None = None,
        height: int | None = None,
        duration_sec: float | None = None,
        fps: int | None = None,
        frames: int | None = None,
        steps: int | None = None,
        cfg: float | None = None,
        shift: float | None = None,
        seed: int | None = None,
        negative_prompt: str | None = None,
        lora_name: str | None = None,
        lora_strength: float | None = None,
        **_extra: Any,
    ) -> dict[str, Any]:
        """Собирает ComfyUI API-граф для Wan 2.2 TI2V-5B или Wan 2.1 1.3B (T2V и I2V)."""
        params = self.resolve_params({
            "model_family": model_family,
            "width": width,
            "height": height,
            "duration_sec": duration_sec,
            "fps": fps,
            "steps": steps,
            "cfg": cfg,
            "shift": shift,
            "seed": seed,
            "negative_prompt": negative_prompt,
            "lora_name": lora_name,
            "lora_strength": lora_strength,
        })
        if frames is not None:
            meta = VIDEO_MODEL_FAMILIES[params["model_family"]]
            max_f = int(meta["max_frames"])
            f_val = _clamp_int(frames, 5, max_f, int(params["frames"]))
            params["frames"] = 4 * max(1, (f_val - 1) // 4) + 1
        eff_diff, eff_enc, eff_vae = self._effective_model_names(params["model_family"])
        diff_name = str(diffusion_model or "").strip() or eff_diff
        enc_name = str(text_encoder or "").strip() or eff_enc
        vae_name = str(vae_model or "").strip() or eff_vae
        if not diff_name or not enc_name or not vae_name:
            raise RuntimeError(
                "Не выбраны модели для видео (diffusion_model / text_encoder / vae_model). "
                "Укажите их в Настройки → Модели → Локальная генерация видео (Wan)."
            )

        fam = params["model_family"]
        clean_ref = str(ref_image_name or "").strip()

        # 1. Diffusion model loader (native safetensors or GGUF)
        if diff_name.lower().endswith(".gguf"):
            unet_node: dict[str, Any] = {
                "class_type": "UnetLoaderGGUF",
                "inputs": {"unet_name": diff_name},
            }
        else:
            unet_node = {
                "class_type": "UNETLoader",
                "inputs": {
                    "unet_name": diff_name,
                    "weight_dtype": "default",
                },
            }

        # 2. Text encoder loader (native or GGUF)
        if enc_name.lower().endswith(".gguf"):
            clip_node: dict[str, Any] = {
                "class_type": "CLIPLoaderGGUF",
                "inputs": {
                    "clip_name": enc_name,
                    "type": "wan",
                },
            }
        else:
            clip_node = {
                "class_type": "CLIPLoader",
                "inputs": {
                    "clip_name": enc_name,
                    "type": "wan",
                },
            }

        workflow: dict[str, Any] = {
            "1": unet_node,
            "2": clip_node,
            "3": {
                "class_type": "VAELoader",
                "inputs": {"vae_name": vae_name},
            },
        }

        model_ref: list[Any] = ["1", 0]
        if params["lora_name"]:
            workflow["4"] = {
                "class_type": "LoraLoaderModelOnly",
                "inputs": {
                    "model": model_ref,
                    "lora_name": params["lora_name"],
                    "strength_model": params["lora_strength"],
                },
            }
            model_ref = ["4", 0]

        workflow["5"] = {
            "class_type": "ModelSamplingSD3",
            "inputs": {
                "model": model_ref,
                "shift": params["shift"],
            },
        }
        workflow["6"] = {
            "class_type": "CLIPTextEncode",
            "inputs": {
                "clip": ["2", 0],
                "text": prompt,
            },
        }
        workflow["7"] = {
            "class_type": "CLIPTextEncode",
            "inputs": {
                "clip": ["2", 0],
                "text": params["negative_prompt"],
            },
        }

        pos_ref: list[Any] = ["6", 0]
        neg_ref: list[Any] = ["7", 0]

        if clean_ref:
            workflow["8"] = {
                "class_type": "LoadImage",
                "inputs": {"image": clean_ref},
            }

        if fam == "wan22_5b":
            latent_inputs: dict[str, Any] = {
                "vae": ["3", 0],
                "width": params["width"],
                "height": params["height"],
                "length": params["frames"],
                "batch_size": 1,
            }
            if clean_ref:
                latent_inputs["start_image"] = ["8", 0]
            workflow["9"] = {
                "class_type": "Wan22ImageToVideoLatent",
                "inputs": latent_inputs,
            }
            latent_ref: list[Any] = ["9", 0]
        else:
            # wan21_1_3b
            if clean_ref:
                workflow["9"] = {
                    "class_type": "WanImageToVideo",
                    "inputs": {
                        "positive": ["6", 0],
                        "negative": ["7", 0],
                        "vae": ["3", 0],
                        "width": params["width"],
                        "height": params["height"],
                        "length": params["frames"],
                        "batch_size": 1,
                        "start_image": ["8", 0],
                    },
                }
                pos_ref = ["9", 0]
                neg_ref = ["9", 1]
                latent_ref = ["9", 2]
            else:
                workflow["9"] = {
                    "class_type": "EmptyHunyuanLatentVideo",
                    "inputs": {
                        "width": params["width"],
                        "height": params["height"],
                        "length": params["frames"],
                        "batch_size": 1,
                    },
                }
                latent_ref = ["9", 0]

        workflow["10"] = {
            "class_type": "KSampler",
            "inputs": {
                "model": ["5", 0],
                "positive": pos_ref,
                "negative": neg_ref,
                "latent_image": latent_ref,
                "seed": params["seed"],
                "steps": params["steps"],
                "cfg": params["cfg"],
                "sampler_name": params.get("sampler_name", "uni_pc"),
                "scheduler": "simple",
                "denoise": 1.0,
            },
        }
        workflow["11"] = {
            "class_type": "VAEDecode",
            "inputs": {
                "samples": ["10", 0],
                "vae": ["3", 0],
            },
        }
        workflow["12"] = {
            "class_type": "CreateVideo",
            "inputs": {
                "images": ["11", 0],
                "fps": float(params["fps"]),
            },
        }
        prefix = f"llm_vid_{uuid.uuid4().hex[:10]}"
        workflow["13"] = {
            "class_type": "SaveVideo",
            "inputs": {
                "video": ["12", 0],
                "filename_prefix": prefix,
                "format": "mp4",
                "codec": "auto",
            },
        }
        return workflow

    # ---------- Safe Generation Pipeline (Shared GPU Lock + VRAM Swap) ----------

    @staticmethod
    def extract_video_output(outputs: dict[str, Any]) -> dict[str, Any] | None:
        """
        Извлекает метаданные сохранённого видео из /history/{prompt_id}.
        В ComfyUI SaveVideo возвращает ui.PreviewVideo, который сериализуется под ключом 'images'.
        """
        for node_out in (outputs or {}).values():
            if not isinstance(node_out, dict):
                continue
            for key in ("videos", "images", "gifs"):
                items = node_out.get(key) or []
                if isinstance(items, list) and items:
                    for item in items:
                        if isinstance(item, dict) and item.get("filename"):
                            return dict(item)
        return None

    async def generate_video(
        self,
        prompt: str,
        dest_path: Path,
        *,
        ref_image_path: Path | None = None,
        params: dict[str, Any] | None = None,
        allow_when_disabled: bool = False,
        skip_cooldown: bool = False,
        progress_cb: Callable[[dict[str, Any]], None] | None = None,
        cancel_event: asyncio.Event | None = None,
        job_key: tuple[str, int] | None = None,
    ) -> dict[str, Any]:
        if not self.enabled and not allow_when_disabled:
            raise RuntimeError("Генерация видео выключена в настройках.")
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("Генерация видео отменена пользователем.")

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
        async with self.image_gen_mgr.generation_slot(
            "генерацией видео в ComfyUI", _emit, cancel_event, "Генерация видео отменена пользователем."
        ):
            return await self._generate_video_locked(
                prompt,
                dest_path,
                ref_image_path=ref_image_path,
                params=params,
                skip_cooldown=skip_cooldown,
                emit=_emit,
                cancel_event=cancel_event,
                job_key=job_key,
            )

    async def _generate_video_locked(
        self,
        prompt: str,
        dest_path: Path,
        *,
        ref_image_path: Path | None = None,
        params: dict[str, Any] | None = None,
        skip_cooldown: bool = False,
        emit: Callable[..., None] | None = None,
        cancel_event: asyncio.Event | None = None,
        job_key: tuple[str, int] | None = None,
    ) -> dict[str, Any]:
        img_mgr = self.image_gen_mgr

        def _emit(*args: Any, **kwargs: Any) -> None:
            if emit is not None:
                emit(*args, **kwargs)

        def _check_cancel() -> None:
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("Генерация видео отменена пользователем.")

        resolved = self.resolve_params(params)

        async with img_mgr._gpu_lock:
            _check_cancel()
            self._active_job_key = job_key
            _emit("gpu_check", "Термоконтроль GPU", 10, "Проверка температуры видеокарты и паузы охлаждения…")
            if not skip_cooldown:
                rem = img_mgr.cooldown_remaining()
                if rem > 0:
                    raise RuntimeError(
                        f"Защита видеокарты: подождите {rem} сек. до следующей генерации (охлаждение GPU)."
                    )

            gpu = await img_mgr.get_gpu_telemetry()
            cur_temp = int(gpu["temp_c"]) if (gpu.get("available") and gpu.get("temp_c") is not None) else None
            max_temp = int(img_mgr._settings.get("max_gpu_temp_c", 80))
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
                        f"Защита видеокарты: температура GPU {cur_temp}°C достигла лимита {max_temp}°C. Генерация видео отменена."
                    )

            prev_llama_model: str | None = None
            was_llama_running = False
            if img_mgr._settings.get("vram_swap_with_llama", True) and img_mgr.llama_mgr is not None:
                try:
                    llama_st = await img_mgr.llama_mgr.get_status()
                    if llama_st.get("status") in ("running", "starting") and llama_st.get("active_model"):
                        prev_llama_model = str(llama_st["active_model"])
                        img_mgr._last_swapped_llama_model = prev_llama_model
                        was_llama_running = True
                        _emit(
                            "vram_swap",
                            "Освобождение VRAM",
                            12,
                            "Временно останавливаю llama-server для освобождения видеопамяти…",
                            gpu_temp=cur_temp,
                        )
                        await img_mgr.llama_mgr.stop()
                        await asyncio.sleep(1.2)
                    elif img_mgr._last_swapped_llama_model:
                        prev_llama_model = img_mgr._last_swapped_llama_model
                        was_llama_running = True
                except Exception:
                    was_llama_running = False

            uploaded_ref: str | None = None
            self._generating_video = True
            try:
                if not await img_mgr.is_api_reachable():
                    if img_mgr._settings.get("autostart_comfyui", True):
                        _emit(
                            "starting_comfyui",
                            "Запуск ComfyUI",
                            16,
                            "Поднимаю сервер ComfyUI и инициализирую CUDA…",
                            gpu_temp=cur_temp,
                        )
                        await img_mgr.start()
                    else:
                        raise RuntimeError(
                            "ComfyUI не запущен. Нажмите «Запустить ComfyUI» в разделе Настройки → Модели."
                        )

                base_url = img_mgr._base_url()
                cfg_steps = int(resolved["steps"])
                fam_label = VIDEO_MODEL_FAMILIES[resolved["model_family"]]["short_label"]
                mode = "i2v" if (ref_image_path is not None and ref_image_path.exists()) else "t2v"

                _emit(
                    "preparing",
                    "Подготовка видео-графа",
                    20,
                    f"Собираю {fam_label} ({mode.upper()}, {resolved['width']}×{resolved['height']}, {resolved['frames']} кадров)…",
                    total_steps=cfg_steps,
                    gpu_temp=cur_temp,
                )

                async with httpx.AsyncClient(timeout=60.0, trust_env=False) as client:
                    if mode == "i2v" and ref_image_path is not None:
                        uploaded_ref = await img_mgr._upload_ref_image(client, base_url, ref_image_path)

                    workflow = self.build_wan_workflow(
                        prompt,
                        ref_image_name=uploaded_ref,
                        **resolved,
                    )
                    log_baseline = len(img_mgr._logs)
                    client_id = uuid.uuid4().hex
                    expected_prompt_id_ref: list[str] = [""]
                    ws_stop = asyncio.Event()
                    last_step = 0
                    last_total = cfg_steps

                    def _emit_video_step_progress(s_cur: int, s_tot: int) -> None:
                        nonlocal last_step, last_total
                        last_step = s_cur
                        last_total = s_tot
                        temp_p = f" · GPU {cur_temp}°C" if cur_temp is not None else ""
                        pct_val = 22 + round(72 * min(1.0, s_cur / max(1, s_tot)))
                        _emit(
                            "rendering",
                            f"Рендер видео ({mode.upper()})",
                            pct_val,
                            f"Шаг {s_cur} из {s_tot} · {resolved['frames']} кадров{temp_p}",
                            step=s_cur,
                            total_steps=s_tot,
                            gpu_temp=cur_temp,
                        )

                    ws_task = asyncio.create_task(
                        img_mgr._watch_comfyui_ws_progress(
                            client_id,
                            expected_prompt_id_ref,
                            _emit_video_step_progress,
                            ws_stop,
                        )
                    )
                    video_meta: dict[str, Any] | None = None
                    try:
                        resp = await client.post(
                            f"{base_url}/prompt",
                            json={"prompt": workflow, "client_id": client_id},
                        )
                        if resp.status_code != 200:
                            raise RuntimeError(
                                f"ComfyUI отклонил видео-задачу ({resp.status_code}): {resp.text[:300]}"
                            )
                        payload = resp.json()
                        prompt_id = str(payload.get("prompt_id") or "").strip()
                        if not prompt_id:
                            raise RuntimeError("ComfyUI не вернул prompt_id для видео.")
                        expected_prompt_id_ref[0] = prompt_id

                        _emit(
                            "rendering",
                            f"Загрузка {fam_label}",
                            22,
                            f"Загружаю веса {fam_label} и текстовый энкодер…",
                            step=0,
                            total_steps=cfg_steps,
                            gpu_temp=cur_temp,
                        )

                        step_re = re.compile(r"(?:^|\|\s*)(\d{1,3})\s*/\s*(\d{1,3})\s*\[")
                        poll_iter = 0
                        missing_queue_checks = 0
                        cfg_timeout = int(img_mgr._settings.get("timeout_seconds", 0) or 0)
                        deadline = (time.monotonic() + float(cfg_timeout)) if cfg_timeout > 0 else None

                        while deadline is None or time.monotonic() < deadline:
                            if cancel_event is not None and cancel_event.is_set():
                                await img_mgr.interrupt()
                                raise RuntimeError("Генерация видео отменена пользователем.")
                            await asyncio.sleep(0.9)
                            if cancel_event is not None and cancel_event.is_set():
                                await img_mgr.interrupt()
                                raise RuntimeError("Генерация видео отменена пользователем.")
                            poll_iter += 1
                            if img_mgr._process is not None and img_mgr._process.returncode is not None:
                                raise RuntimeError(
                                    f"Процесс ComfyUI неожиданно завершился во время генерации видео (код {img_mgr._process.returncode})."
                                )
                            cur_logs = list(img_mgr._logs)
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
                                            if (
                                                isinstance(m_item, list)
                                                and len(m_item) >= 2
                                                and m_item[0] == "execution_error"
                                                and isinstance(m_item[1], dict)
                                            ):
                                                err_detail = str(m_item[1].get("exception_message") or "").strip()
                                                if err_detail:
                                                    break
                                        raise RuntimeError(
                                            f"Ошибка ComfyUI при генерации видео: {err_detail[:240]}"
                                            if err_detail
                                            else "ComfyUI сообщил об ошибке при генерации видео."
                                        )
                                    video_meta = self.extract_video_output(item.get("outputs") or {})
                                    if video_meta is not None:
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
                                                    "Видео-задача была прервана или исчезла из очереди ComfyUI."
                                                )
                                        else:
                                            missing_queue_checks = 0
                                except RuntimeError:
                                    raise
                                except Exception:
                                    pass

                            mid_gpu = await img_mgr.get_gpu_telemetry()
                            if mid_gpu.get("available") and mid_gpu.get("temp_c") is not None:
                                cur_temp = int(mid_gpu["temp_c"])
                                if cur_temp >= min(92, max_temp + 6):
                                    await img_mgr.interrupt()
                                    raise RuntimeError(
                                        f"Аварийная остановка рендера видео: температура GPU достигла {cur_temp}°C."
                                    )

                            temp_part = f" · GPU {cur_temp}°C" if cur_temp is not None else ""
                            if last_step > 0 and last_total > 0:
                                _emit_video_step_progress(last_step, last_total)
                            else:
                                _emit(
                                    "rendering",
                                    "Подготовка латента видео",
                                    22,
                                    f"{fam_label} · {resolved['width']}×{resolved['height']} · {resolved['frames']} кадров{temp_part}",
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

                    if video_meta is None:
                        await img_mgr.interrupt()
                        raise RuntimeError(
                            "ComfyUI не вернул готовое видео (превышен таймаут или задача прервана)."
                        )

                    _emit(
                        "downloading",
                        "Кодирование и шифрование MP4",
                        94,
                        "Сохраняю видео в зашифрованное хранилище…",
                        step=last_total,
                        total_steps=last_total,
                        gpu_temp=cur_temp,
                    )
                    vid_type = str(video_meta.get("type") or "output")
                    subfolder = str(video_meta.get("subfolder") or "")
                    fname = str(video_meta["filename"])
                    vid_r = await client.get(
                        f"{base_url}/view",
                        params={"filename": fname, "subfolder": subfolder, "type": vid_type},
                    )
                    if vid_r.status_code != 200 or not vid_r.content:
                        raise RuntimeError("Не удалось получить готовый видеофайл от ComfyUI.")
                    raw_bytes = write_encrypted_file(dest_path, vid_r.content)
                    img_mgr._cleanup_comfy_file(img_mgr.resolve_comfyui_dir(), vid_type, subfolder, fname)

                self._last_error = ""
                return {
                    "ok": True,
                    "path": str(dest_path),
                    "prompt": prompt,
                    "mode": mode,
                    "bytes": raw_bytes,
                    "params": resolved,
                }
            except Exception as exc:
                self._last_error = str(exc)
                raise
            finally:
                self._generating_video = False
                if uploaded_ref:
                    try:
                        comfy_dir_clean = img_mgr.resolve_comfyui_dir()
                        if "/" in uploaded_ref:
                            sub, fn = uploaded_ref.rsplit("/", 1)
                        else:
                            sub, fn = "", uploaded_ref
                        img_mgr._cleanup_comfy_file(comfy_dir_clean, "input", sub, fn)
                    except Exception:
                        pass
                try:
                    await img_mgr.free_vram()
                except Exception:
                    pass
                if img_mgr._settings.get("vram_swap_with_llama", True) and img_mgr._process is not None:
                    try:
                        await img_mgr.stop()
                    except Exception:
                        pass
                img_mgr._last_gen_finished_ts = time.monotonic()
                if was_llama_running and prev_llama_model and img_mgr.llama_mgr is not None:
                    _emit(
                        "restoring",
                        "Восстановление локальной LLM",
                        97,
                        "Освобождаю VRAM и возвращаю llama-server…",
                        gpu_temp=cur_temp,
                    )
                    try:
                        await asyncio.sleep(0.8)
                        await img_mgr.llama_mgr.start_or_restart(prev_llama_model)
                        img_mgr._last_swapped_llama_model = None
                    except Exception as restore_exc:
                        img_mgr._logs.append(f"[vram-swap] Не удалось перезапустить llama-server: {restore_exc}")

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

    def active_job_count(self, chat_id: str) -> int:
        cid = str(chat_id)
        return sum(
            1
            for (k_cid, _), val in self._jobs.items()
            if k_cid == cid and val.get("status") == "pending"
        )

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
            await self.image_gen_mgr.interrupt()
        return cancelled_ids
