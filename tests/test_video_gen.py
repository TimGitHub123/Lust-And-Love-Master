from __future__ import annotations

import base64
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.crypto import write_encrypted_file
from backend.llm_engine import BaseLLMEngine
from backend.main import create_app
from backend.routers import auth as auth_router
from backend.services.image_gen import ImageGenManager
from backend.services.video_gen import VideoGenManager, snap_wan_frames


class _StubLocalEngine(BaseLLMEngine):
    def load(self) -> None:
        self.is_loaded = True

    async def complete_once(self, messages, **kwargs) -> str:
        return "stub-complete"

    async def stream_generate(self, messages, **kwargs):
        yield "Она посмотрела на окно, где тихо падал снег."


def _register_and_login(
    client: TestClient,
    sent_codes: dict[str, str],
    email: str = "video@example.com",
    password: str = "secret123",
) -> None:
    r_send = client.post("/api/auth/register/send-code", json={"email": email})
    assert r_send.status_code == 200
    r_reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "code": sent_codes[email]},
    )
    assert r_reg.status_code == 201


def _wait_for_video_job(client: TestClient, chat_id: str, msg_id: int, timeout: float = 4.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        r = client.get(f"/api/chats/{chat_id}/messages/{msg_id}/video-status")
        assert r.status_code == 200
        data = r.json()
        if data.get("status") in ("done", "error", "cancelled"):
            return data
        time.sleep(0.05)
    raise AssertionError("Video job did not finish in time")


def test_snap_wan_frames_formula() -> None:
    # 3s * 16fps = 48 -> snapped to 4*n+1 = 49
    assert snap_wan_frames(3.0, 16) == 49
    # 2s * 16fps = 32 -> 33
    assert snap_wan_frames(2.0, 16) == 33
    # 5s * 24fps = 120 -> 121
    assert snap_wan_frames(5.0, 24) == 121
    # clamped by max_frames
    assert snap_wan_frames(8.0, 24, max_frames=81) == 81
    # minimum 5 and always satisfies (n - 1) % 4 == 0
    for dur in (0.1, 1.0, 1.5, 2.5, 3.0, 4.0, 5.0):
        for fps in (16, 24):
            val = snap_wan_frames(dur, fps)
            assert val >= 5
            assert (val - 1) % 4 == 0


def test_wan_workflow_builders_and_gguf(tmp_path: Path) -> None:
    img_mgr = ImageGenManager(project_root=tmp_path, data_dir=tmp_path / "data")
    vid_mgr = VideoGenManager(image_gen_mgr=img_mgr, data_dir=tmp_path / "data")

    # Wan 2.2 T2V
    wf_22_t2v = vid_mgr.build_wan_workflow(
        "cinematic rain on neon street",
        model_family="wan22_5b",
        diffusion_model="wan2.2_ti2v_5b_fp8.safetensors",
        text_encoder="umt5_xxl_fp8_e4m3fn_scaled.safetensors",
        vae_model="wan2.2_vae.safetensors",
        width=835,  # aligns to 832 (mult 32)
        height=490,  # aligns to 480 (mult 32)
        duration_sec=3.0,
        fps=16,
        steps=20,
        cfg=5.0,
        shift=5.0,
        seed=42,
    )
    assert wf_22_t2v["1"]["class_type"] == "UNETLoader"
    assert wf_22_t2v["2"]["class_type"] == "CLIPLoader"
    assert wf_22_t2v["2"]["inputs"]["type"] == "wan"
    assert wf_22_t2v["9"]["class_type"] == "Wan22ImageToVideoLatent"
    assert wf_22_t2v["9"]["inputs"]["width"] == 832
    assert wf_22_t2v["9"]["inputs"]["height"] == 480
    assert wf_22_t2v["9"]["inputs"]["length"] == 49
    assert "start_image" not in wf_22_t2v["9"]["inputs"]
    assert "4" not in wf_22_t2v  # no LoRA node
    assert wf_22_t2v["12"]["class_type"] == "CreateVideo"
    assert wf_22_t2v["13"]["class_type"] == "SaveVideo"
    assert wf_22_t2v["13"]["inputs"]["format"] == "mp4"

    # Wan 2.2 I2V + LoRA + GGUF
    wf_22_i2v = vid_mgr.build_wan_workflow(
        "gentle breathing",
        ref_image_name="start.png",
        model_family="wan22_5b",
        diffusion_model="wan2.2_ti2v_5b_Q4_K_M.gguf",
        text_encoder="umt5_xxl_Q4_K_M.gguf",
        vae_model="wan2.2_vae.safetensors",
        lora_name="wan22_lightning.safetensors",
        lora_strength=0.85,
        steps=6,
    )
    assert wf_22_i2v["1"]["class_type"] == "UnetLoaderGGUF"
    assert wf_22_i2v["2"]["class_type"] == "CLIPLoaderGGUF"
    assert wf_22_i2v["4"]["class_type"] == "LoraLoaderModelOnly"
    assert wf_22_i2v["4"]["inputs"]["lora_name"] == "wan22_lightning.safetensors"
    assert wf_22_i2v["5"]["inputs"]["model"] == ["4", 0]
    assert wf_22_i2v["8"]["class_type"] == "LoadImage"
    assert wf_22_i2v["9"]["inputs"]["start_image"] == ["8", 0]

    # Wan 2.1 1.3B T2V
    wf_21_t2v = vid_mgr.build_wan_workflow(
        "ocean waves",
        model_family="wan21_1_3b",
        diffusion_model="wan2.1_t2v_1.3b.safetensors",
        text_encoder="umt5_xxl_fp8.safetensors",
        vae_model="wan_2.1_vae.safetensors",
        width=840,  # aligns to 832 (mult 16)
        height=480,
    )
    assert wf_21_t2v["9"]["class_type"] == "EmptyHunyuanLatentVideo"
    assert wf_21_t2v["10"]["inputs"]["latent_image"] == ["9", 0]

    # Wan 2.1 1.3B I2V
    wf_21_i2v = vid_mgr.build_wan_workflow(
        "camera pan",
        ref_image_name="frame.png",
        model_family="wan21_1_3b",
        diffusion_model="wan2.1_i2v.safetensors",
        text_encoder="umt5_xxl_fp8.safetensors",
        vae_model="wan_2.1_vae.safetensors",
    )
    assert wf_21_i2v["9"]["class_type"] == "WanImageToVideo"
    assert wf_21_i2v["9"]["inputs"]["start_image"] == ["8", 0]
    assert wf_21_i2v["10"]["inputs"]["positive"] == ["9", 0]
    assert wf_21_i2v["10"]["inputs"]["negative"] == ["9", 1]
    assert wf_21_i2v["10"]["inputs"]["latent_image"] == ["9", 2]

    # extract_video_output supports SaveVideo's PreviewVideo 'images' key as well as 'videos'/'gifs'
    assert VideoGenManager.extract_video_output({"13": {"images": [{"filename": "a.mp4", "type": "output"}], "animated": (True,)}})["filename"] == "a.mp4"
    assert VideoGenManager.extract_video_output({"13": {"videos": [{"filename": "b.mp4", "type": "output"}]}})["filename"] == "b.mp4"
    assert VideoGenManager.extract_video_output({"13": {"gifs": [{"filename": "c.mp4", "type": "output"}]}})["filename"] == "c.mp4"


def test_video_endpoints_range_streaming_and_no_auto_animation(tmp_path: Path, monkeypatch) -> None:
    sent_codes: dict[str, str] = {}

    async def _fake_send_code(_cfg, to_email: str, _purpose: str, code: str) -> dict[str, bool]:
        sent_codes[to_email] = code
        return {"sent": True, "dev_mode": True}

    monkeypatch.setattr(auth_router, "send_verification_code", _fake_send_code)

    cfg = Settings(
        llm_backend="mock",
        model_name="local-mock",
        db_path=tmp_path / "video.db",
        encrypt_data_at_rest=True,
    )
    app = create_app(app_settings=cfg, engine=_StubLocalEngine(cfg))
    ctx = app.state.ctx
    vid_mgr: VideoGenManager = ctx.video_gen_mgr
    img_mgr: ImageGenManager = ctx.image_gen_mgr

    calls: list[dict[str, Any]] = []
    fake_mp4 = b"0123456789ABCDEF-FAKE-MP4-BYTES-XYZ"

    async def _fake_generate_video(
        prompt: str,
        dest_path: Path,
        *,
        ref_image_path: Path | None = None,
        params: dict[str, Any] | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        calls.append({"prompt": prompt, "ref": ref_image_path, "params": params})
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        write_encrypted_file(dest_path, fake_mp4)
        return {"ok": True, "path": str(dest_path), "bytes": len(fake_mp4)}

    monkeypatch.setattr(vid_mgr, "generate_video", _fake_generate_video)

    with TestClient(app) as client:
        _register_and_login(client, sent_codes)

        # Settings status & patch
        r_st = client.get("/api/video-gen/status")
        assert r_st.status_code == 200
        assert r_st.json()["enabled"] is False

        r_patch = client.patch(
            "/api/video-gen/settings",
            json={"enabled": True, "model_family": "wan22_5b", "width": 832, "height": 480, "fps": 16},
        )
        assert r_patch.status_code == 200
        assert r_patch.json()["enabled"] is True

        # Create regular chat and run T2V
        r_chat = client.post("/api/chats", json={"title": "Video Chat", "story_mode": False})
        assert r_chat.status_code == 201
        chat_id = r_chat.json()["id"]

        r_gen = client.post(
            f"/api/chats/{chat_id}/generate-video",
            json={"prompt": "lanterns floating over river", "duration_sec": 3, "fps": 16, "steps": 12},
        )
        assert r_gen.status_code == 200
        gen_data = r_gen.json()
        assert gen_data["mode"] == "t2v"
        a_id = gen_data["assistant_message"]["id"]

        job = _wait_for_video_job(client, chat_id, a_id)
        assert job["status"] == "done"
        video_url = job["video_url"]

        # Full GET (200 OK + Accept-Ranges)
        r_full = client.get(video_url)
        assert r_full.status_code == 200
        assert r_full.headers.get("accept-ranges") == "bytes"
        assert r_full.content == fake_mp4

        # Partial Range GET (206 Partial Content for iOS Safari)
        r_part = client.get(video_url, headers={"Range": "bytes=0-15"})
        assert r_part.status_code == 206
        assert r_part.headers.get("content-range") == f"bytes 0-15/{len(fake_mp4)}"
        assert r_part.content == fake_mp4[:16]

        # Suffix range
        r_suf = client.get(video_url, headers={"Range": "bytes=-8"})
        assert r_suf.status_code == 206
        assert r_suf.content == fake_mp4[-8:]

        # Invalid range -> 416
        r_bad = client.get(video_url, headers={"Range": "bytes=9999-10000"})
        assert r_bad.status_code == 416

        # I2V from composer with data URL
        tiny_png = base64.b64encode(b"\x89PNG\r\n\x1a\nFAKEPNG").decode("ascii")
        r_i2v = client.post(
            f"/api/chats/{chat_id}/generate-video",
            json={"prompt": "soft wind", "images": [f"data:image/png;base64,{tiny_png}"]},
        )
        assert r_i2v.status_code == 200
        assert r_i2v.json()["mode"] == "i2v"
        i2v_job = _wait_for_video_job(client, chat_id, r_i2v.json()["assistant_message"]["id"])
        assert i2v_job["status"] == "done"
        assert calls[-1]["ref"] is not None

        # Manual animate of an existing message image
        safe_chat = chat_id
        img_dir = img_mgr.images_root / safe_chat
        img_dir.mkdir(parents=True, exist_ok=True)
        write_encrypted_file(img_dir / "scene_1.png", b"\x89PNG\r\n\x1a\nSCENE")
        img_msg = ctx.db.add_message(chat_id, "assistant", "Сцена у камина")
        ctx.db.update_message_image(chat_id, img_msg["id"], f"/api/chats/{chat_id}/images/scene_1.png", "cozy fireplace")

        r_anim = client.post(
            f"/api/chats/{chat_id}/messages/{img_msg['id']}/animate",
            json={"custom_prompt": "flickering firelight"},
        )
        assert r_anim.status_code == 200
        assert r_anim.json()["mode"] == "i2v"
        anim_job = _wait_for_video_job(client, chat_id, img_msg["id"])
        assert anim_job["status"] == "done"
        assert calls[-1]["prompt"] == "flickering firelight"

        # Story turn must NOT trigger automatic video generation even when video_gen_mgr.enabled is True
        r_story = client.post("/api/chats", json={"title": "Story No Auto Video", "story_mode": True})
        assert r_story.status_code == 201
        story_id = r_story.json()["id"]
        calls_before = len(calls)
        r_turn = client.post(
            f"/api/chats/{story_id}/messages",
            json={"content": "Я открываю окно."},
        )
        assert r_turn.status_code == 200
        _ = r_turn.text  # consume SSE stream
        assert len(calls) == calls_before


def test_setup_config_video_presets() -> None:
    import json

    cfg_path = Path(__file__).resolve().parent.parent / "setup_config.json"
    data = json.loads(cfg_path.read_text(encoding="utf-8"))
    vm = data.get("video_model")
    assert isinstance(vm, dict)
    assert vm.get("enabled") is True
    assert vm.get("active_preset") in ("wan22_5b", "wan21_1_3b", "all")
    presets = vm.get("presets") or {}
    for preset_key in ("wan22_5b", "wan21_1_3b"):
        assert preset_key in presets, f"Missing video preset: {preset_key}"
        files = presets[preset_key].get("files") or []
        targets = [f.get("target_rel", "") for f in files]
        assert any(t.startswith("models/diffusion_models/") for t in targets)
        assert any(t.startswith("models/vae/") for t in targets)
        assert any(t.startswith("models/text_encoders/") for t in targets)
        assert any(t.startswith("models/loras/") for t in targets)
        for item in files:
            assert item.get("hf_repo")
            assert item.get("hf_filename")
            assert item.get("target_rel")

