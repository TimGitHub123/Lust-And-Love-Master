from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.gemini_cli_engine import HybridLogicEngine
from backend.llm_engine import BaseLLMEngine
from backend.main import create_app
from backend.queue_manager import GenerationQueue
from backend.routers import auth as auth_router
from backend.routers import story as story_router


def _register_user(client: TestClient, codes: dict[str, str], email: str, password: str = "secret123") -> None:
    r_send = client.post("/api/auth/register/send-code", json={"email": email})
    assert r_send.status_code == 200
    r_reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "code": codes[email]},
    )
    assert r_reg.status_code == 201


def test_gpu_slot_released_before_cloud_post_turn_analysis(tmp_path: Path, monkeypatch) -> None:
    sent_codes: dict[str, str] = {}

    async def _fake_send_code(_cfg, to_email: str, _purpose: str, code: str) -> dict[str, bool]:
        sent_codes[to_email] = code
        return {"sent": True, "dev_mode": True}

    monkeypatch.setattr(auth_router, "send_verification_code", _fake_send_code)

    observed: dict[str, int | None] = {
        "during_stream": None,
        "during_analysis": None,
    }
    queue_ref: dict[str, GenerationQueue | None] = {"queue": None}

    class _QueueSpyLocalEngine(BaseLLMEngine):
        def load(self) -> None:
            self.is_loaded = True

        async def complete_once(self, messages, **kwargs) -> str:
            raise AssertionError("Local complete_once should not run when cloud API is active")

        async def stream_generate(self, messages, **kwargs):
            q = queue_ref["queue"]
            observed["during_stream"] = q.stats()["active"] if q is not None else None
            yield "*Локальная модель отвечает.*"

    cfg = Settings(
        llm_backend="mock",
        model_name="local-mock",
        db_path=tmp_path / "gpu_slot.db",
        encrypt_data_at_rest=False,
    )
    spy_local = _QueueSpyLocalEngine(cfg)
    app = create_app(app_settings=cfg, engine=spy_local)
    ctx = app.state.ctx
    queue_ref["queue"] = ctx.gen_queue

    async def _fake_cloud_complete(messages, **kwargs) -> str:
        observed["during_analysis"] = ctx.gen_queue.stats()["active"]
        return json.dumps({"characters": [], "current_scene": "Зал"}, ensure_ascii=False)

    monkeypatch.setattr(ctx.gemini_cli_mgr, "is_active", lambda: True)
    monkeypatch.setattr(ctx.gemini_cli_mgr, "complete_messages", _fake_cloud_complete)

    with TestClient(app) as client:
        _register_user(client, sent_codes, "gpu@example.com")
        chat = client.post(
            "/api/chats",
            json={"title": "Лок. текст + облачный анализ", "story_mode": True, "story_engine_mode": "local_only"},
        ).json()
        cid = chat["id"]

        with client.stream("POST", f"/api/chats/{cid}/messages", json={"content": "*осматриваюсь*"}) as resp:
            assert resp.status_code == 200
            _ = list(resp.iter_lines())

        assert observed["during_stream"] == 1
        assert observed["during_analysis"] == 0
        assert ctx.gen_queue.stats()["active"] == 0


def test_local_director_defers_gpu_slot_until_stream(tmp_path: Path, monkeypatch) -> None:
    sent_codes: dict[str, str] = {}

    async def _fake_send_code(_cfg, to_email: str, _purpose: str, code: str) -> dict[str, bool]:
        sent_codes[to_email] = code
        return {"sent": True, "dev_mode": True}

    monkeypatch.setattr(auth_router, "send_verification_code", _fake_send_code)

    observed: dict[str, int | None] = {
        "during_director": None,
        "during_stream": None,
        "during_analysis": None,
    }
    queue_ref: dict[str, GenerationQueue | None] = {"queue": None}

    class _StreamSpyEngine(BaseLLMEngine):
        def load(self) -> None:
            self.is_loaded = True

        async def stream_generate(self, messages, **kwargs):
            q = queue_ref["queue"]
            observed["during_stream"] = q.stats()["active"] if q is not None else None
            yield "*Сцена по плану режиссёра.*"

    cfg = Settings(
        llm_backend="mock",
        model_name="local-mock",
        db_path=tmp_path / "director_slot.db",
        encrypt_data_at_rest=False,
    )
    spy_local = _StreamSpyEngine(cfg)
    app = create_app(app_settings=cfg, engine=spy_local)
    ctx = app.state.ctx
    queue_ref["queue"] = ctx.gen_queue

    async def _fake_plan_story_turn(*args, **kwargs) -> str:
        observed["during_director"] = ctx.gen_queue.stats()["active"]
        return "- План сцены"

    async def _fake_cloud_complete(messages, **kwargs) -> str:
        observed["during_analysis"] = ctx.gen_queue.stats()["active"]
        return json.dumps({"characters": [], "current_scene": "Сад"}, ensure_ascii=False)

    monkeypatch.setattr(story_router, "plan_story_turn", _fake_plan_story_turn)
    monkeypatch.setattr(ctx.gemini_cli_mgr, "is_active", lambda: True)
    monkeypatch.setattr(ctx.gemini_cli_mgr, "complete_messages", _fake_cloud_complete)

    with TestClient(app) as client:
        _register_user(client, sent_codes, "dir@example.com")
        chat = client.post(
            "/api/chats",
            json={"title": "Режиссёр", "story_mode": True, "story_engine_mode": "local_director"},
        ).json()
        cid = chat["id"]

        with client.stream("POST", f"/api/chats/{cid}/messages", json={"content": "*иду в сад*"}) as resp:
            assert resp.status_code == 200
            _ = list(resp.iter_lines())

        assert observed["during_director"] == 0
        assert observed["during_stream"] == 1
        assert observed["during_analysis"] == 0
        assert ctx.gen_queue.stats()["active"] == 0


def test_hybrid_logic_engine_serializes_local_fallback_via_gen_queue() -> None:
    async def _run():
        queue = GenerationQueue(max_concurrent=1, max_queue_size=4)
        observed: dict[str, int] = {}

        class _LocalSpy(BaseLLMEngine):
            def load(self) -> None:
                self.is_loaded = True

            async def complete_once(self, messages, **kwargs) -> str:
                observed["active_during_local"] = queue.stats()["active"]
                return "ok-local"

            async def stream_generate(self, messages, **kwargs):
                yield ""

        class _FailingCloud:
            runtime_engine = "gemini"
            last_error = ""
            success_count = 0
            fallback_count = 0

            def is_active(self) -> bool:
                return True

            async def complete_messages(self, messages, **kwargs) -> str:
                observed["active_during_cloud"] = queue.stats()["active"]
                raise RuntimeError("cloud failed")

        engine = HybridLogicEngine(_LocalSpy(Settings(llm_backend="mock")), _FailingCloud(), gen_queue=queue)
        out = await engine.complete_once(
            [{"role": "user", "content": "hi"}],
            temperature=0.2,
            max_tokens=32,
            top_p=0.9,
        )
        assert out == "ok-local"
        assert observed["active_during_cloud"] == 0
        assert observed["active_during_local"] == 1
        assert queue.stats()["active"] == 0

    asyncio.run(_run())
