from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.gemini_cli_engine import active_gemini_user_ctx
from backend.llm_engine import BaseLLMEngine
from backend.main import create_app
from backend.routers import auth as auth_router
from backend.routers import deps as deps_module


class _SpyLocalEngine(BaseLLMEngine):
    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.complete_calls = 0

    def load(self) -> None:
        self.is_loaded = True

    async def complete_once(self, messages, **kwargs) -> str:
        self.complete_calls += 1
        return "local-fallback-response"

    async def stream_generate(self, messages, **kwargs):
        yield "Локальный ответ сцены."


def _register_user(client: TestClient, codes: dict[str, str], email: str, password: str = "secret123") -> None:
    r_send = client.post("/api/auth/register/send-code", json={"email": email})
    assert r_send.status_code == 200
    r_reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "code": codes[email]},
    )
    assert r_reg.status_code == 201


def test_auxiliary_story_endpoints_route_through_logic_llm(tmp_path: Path, monkeypatch) -> None:
    sent_codes: dict[str, str] = {}

    async def _fake_send_code(_cfg, to_email: str, _purpose: str, code: str) -> dict[str, bool]:
        sent_codes[to_email] = code
        return {"sent": True, "dev_mode": True}

    monkeypatch.setattr(auth_router, "send_verification_code", _fake_send_code)
    monkeypatch.setattr(deps_module, "AUTO_SUMMARIZE_THRESHOLD", 2)

    cfg = Settings(
        llm_backend="mock",
        model_name="local-mock",
        db_path=tmp_path / "hybrid.db",
        encrypt_data_at_rest=False,
    )
    local_engine = _SpyLocalEngine(cfg)
    app = create_app(app_settings=cfg, engine=local_engine)
    ctx = app.state.ctx

    cloud_calls: list[str] = []
    fail_cloud = {"enabled": False}

    async def _fake_complete_messages(messages, **kwargs) -> str:
        sys_txt = (messages[0].get("content") or "") if messages else ""
        cloud_calls.append(sys_txt[:60])
        if fail_cloud["enabled"]:
            raise RuntimeError("Simulated cloud outage")
        if "World State Engine" in sys_txt:
            return json.dumps(
                {
                    "characters": [],
                    "current_scene": "Кабинет. Рядом Марк.",
                    "story_summary_append": "Новый поворот через облако.",
                },
                ensure_ascii=False,
            )
        if "аналитик интерактивных" in sys_txt:
            return json.dumps(
                {
                    "title": "Импортированная облаком",
                    "world_setting": "Город в тумане",
                    "protagonist_profile": "Алина, журналистка",
                    "current_scene": "Вход в архив",
                    "story_summary": "Алина нашла ключ.",
                    "characters": [
                        {"name": "Алина", "tag": "protagonist", "role": "ГГ", "relationship": 0}
                    ],
                },
                ensure_ascii=False,
            )
        return "Облачный результат."

    monkeypatch.setattr(ctx.gemini_cli_mgr, "is_active", lambda: True)
    monkeypatch.setattr(ctx.gemini_cli_mgr, "complete_messages", _fake_complete_messages)

    with TestClient(app) as client:
        _register_user(client, sent_codes, "user@example.com")
        chat = client.post(
            "/api/chats",
            json={"title": "История", "story_mode": True, "story_engine_mode": "local_only"},
        ).json()
        cid = chat["id"]

        # Наполняем переписку для summarize и автосжатия
        for i in range(20):
            ctx.db.add_message(cid, "user" if i % 2 == 0 else "assistant", f"Реплика {i}")

        # 1. /summarize использует logic_llm -> cloud
        r_sum = client.post(f"/api/chats/{cid}/summarize")
        assert r_sum.status_code == 200
        assert r_sum.json()["story_summary"] == "Облачный результат."
        assert local_engine.complete_calls == 0

        # 2. /graph-narrative использует logic_llm -> cloud
        r_nar = client.post(
            f"/api/chats/{cid}/graph-narrative",
            json={"graph_type": "relationships", "changes": ["Марк поссорился с Алиной"]},
        )
        assert r_nar.status_code == 200
        assert r_nar.json()["narrative"] == "Облачный результат."
        assert local_engine.complete_calls == 0

        # 3. /import-story использует logic_llm -> cloud
        r_imp = client.post(
            "/api/chats/import-story",
            json={
                "content": "Пользователь: Привет\nАссистент: Она вошла в старый архив.",
                "filename": "story.txt",
                "analyze_with_ai": True,
            },
        )
        assert r_imp.status_code == 201
        assert r_imp.json()["chat"]["title"] == "Импортированная облаком"
        assert local_engine.complete_calls == 0

        # 4. Автосжатие в /messages использует logic_llm -> cloud
        with client.stream("POST", f"/api/chats/{cid}/messages", json={"content": "*оглядываюсь*"}) as resp:
            assert resp.status_code == 200
            _ = list(resp.iter_lines())
        assert local_engine.complete_calls == 0
        assert len(cloud_calls) >= 4

        # 5. При отказе облака /summarize откатывается на локальный llm
        fail_cloud["enabled"] = True
        r_fb = client.post(f"/api/chats/{cid}/summarize")
        assert r_fb.status_code == 200
        assert r_fb.json()["story_summary"] == "local-fallback-response"
        assert local_engine.complete_calls == 1


def test_world_state_worker_propagates_user_api_context(tmp_path: Path) -> None:
    observed: dict[str, Any] = {}

    class _CtxSpyLogicEngine(BaseLLMEngine):
        def load(self) -> None:
            self.is_loaded = True

        async def complete_once(self, messages, **kwargs) -> str:
            observed["ctx"] = active_gemini_user_ctx.get()
            return "{}"

        async def stream_generate(self, messages, **kwargs):
            yield ""

    cfg = Settings(
        llm_backend="mock",
        db_path=tmp_path / "worker_ctx.db",
        encrypt_data_at_rest=False,
    )
    app = create_app(app_settings=cfg)
    db = app.state.ctx.db
    user = db.create_user("ctx@example.com", "secret123")
    chat = db.create_chat(user["id"], "Test", "sys", story_mode=True)

    from backend.services.world_state_worker import WorldStateWorker

    worker = WorldStateWorker(db=db, logic_llm=_CtxSpyLogicEngine(cfg), concurrency=1)

    async def _run():
        # Запускаем цикл воркера при пустом ContextVar (как в lifespan)
        assert active_gemini_user_ctx.get() is None
        worker.start()
        try:
            personal_ctx = {
                "user_id": user["id"],
                "api_service": "groq",
                "api_mode": "personal",
                "enabled": True,
                "personal_api_key": "gsk_test_personal_key_123456",
            }
            tok = active_gemini_user_ctx.set(personal_ctx)
            try:
                await worker.run_turn_analysis(
                    chat_id=chat["id"],
                    user_id=user["id"],
                    chat=chat,
                    characters=[],
                    user_text="привет",
                    assistant_text="ответ",
                    world_graph=db.get_world_graph(chat["id"]),
                )
            finally:
                active_gemini_user_ctx.reset(tok)
        finally:
            await worker.stop()

    asyncio.run(_run())
    assert observed.get("ctx") == {
        "user_id": user["id"],
        "api_service": "groq",
        "api_mode": "personal",
        "enabled": True,
        "personal_api_key": "gsk_test_personal_key_123456",
    }


def test_story_stream_reports_hybrid_route_and_actual_local_model(tmp_path: Path, monkeypatch) -> None:
    sent_codes: dict[str, str] = {}

    async def _fake_send_code(_cfg, to_email: str, _purpose: str, code: str) -> dict[str, bool]:
        sent_codes[to_email] = code
        return {"sent": True, "dev_mode": True}

    monkeypatch.setattr(auth_router, "send_verification_code", _fake_send_code)

    cfg = Settings(
        llm_backend="mock",
        model_name="local-mock",
        db_path=tmp_path / "story_route.db",
        encrypt_data_at_rest=False,
    )
    local_engine = _SpyLocalEngine(cfg)
    app = create_app(app_settings=cfg, engine=local_engine)
    ctx = app.state.ctx

    async def _fake_llama_status() -> dict[str, Any]:
        return {"active_model_name": "story-local-8b.gguf", "model_name": "story-local-8b.gguf"}

    async def _fake_worker(**kwargs: Any) -> dict[str, Any]:
        return {
            "turn_updates": {},
            "chat": kwargs["chat"],
            "characters": kwargs["characters"],
            "world_graph": kwargs["world_graph"],
        }

    monkeypatch.setattr(ctx.llama_mgr, "get_status", _fake_llama_status)
    monkeypatch.setattr(ctx.world_worker, "run_turn_analysis", _fake_worker)

    with TestClient(app) as client:
        _register_user(client, sent_codes, "story-route@example.com")
        chat = client.post(
            "/api/chats",
            json={"title": "Гибридная история", "story_mode": True, "story_engine_mode": "local_only"},
        ).json()

        events: list[dict[str, Any]] = []
        with client.stream(
            "POST",
            f"/api/chats/{chat['id']}/messages",
            json={"content": "*осматриваюсь*"},
        ) as resp:
            assert resp.status_code == 200
            for line in resp.iter_lines():
                if line.startswith("data:"):
                    events.append(json.loads(line[5:].strip()))

    routing = next(event for event in events if event.get("type") == "routing")
    assert routing["engine"] == "local"
    model_used = next(event for event in events if event.get("type") == "model_used")
    assert model_used["engine"] == "local"
    assert model_used["model_name"] == "story-local-8b"


def test_new_story_defaults_to_hybrid_local_director(tmp_path: Path, monkeypatch) -> None:
    sent_codes: dict[str, str] = {}

    async def _fake_send_code(_cfg, to_email: str, _purpose: str, code: str) -> dict[str, bool]:
        sent_codes[to_email] = code
        return {"sent": True, "dev_mode": True}

    monkeypatch.setattr(auth_router, "send_verification_code", _fake_send_code)
    cfg = Settings(
        llm_backend="mock",
        db_path=tmp_path / "story_default.db",
        encrypt_data_at_rest=False,
    )

    with TestClient(create_app(app_settings=cfg)) as client:
        _register_user(client, sent_codes, "story-default@example.com")
        created = client.post("/api/chats", json={"title": "Новая история", "story_mode": True})

    assert created.status_code == 201
    assert created.json()["story_engine_mode"] == "local_director"


def test_local_web_search_answer_reports_local_model(tmp_path: Path, monkeypatch) -> None:
    sent_codes: dict[str, str] = {}

    async def _fake_send_code(_cfg, to_email: str, _purpose: str, code: str) -> dict[str, bool]:
        sent_codes[to_email] = code
        return {"sent": True, "dev_mode": True}

    monkeypatch.setattr(auth_router, "send_verification_code", _fake_send_code)
    cfg = Settings(
        llm_backend="mock",
        model_name="local-web-search",
        db_path=tmp_path / "local_web_search.db",
        encrypt_data_at_rest=False,
    )
    local_engine = _SpyLocalEngine(cfg)

    async def _fake_decide_web_search(*_args: Any, **_kwargs: Any) -> dict[str, str]:
        return {"action": "answer", "content": "локальный ответ", "reasoning": ""}

    local_engine.decide_web_search = _fake_decide_web_search  # type: ignore[method-assign]
    app = create_app(app_settings=cfg, engine=local_engine)
    monkeypatch.setattr(app.state.ctx.gemini_cli_mgr, "is_active", lambda: False)

    with TestClient(app) as client:
        _register_user(client, sent_codes, "local-search@example.com")
        chat = client.post("/api/chats", json={"title": "Обычный чат"}).json()
        events: list[dict[str, Any]] = []
        with client.stream(
            "POST",
            f"/api/chats/{chat['id']}/messages",
            json={"content": "найди свежие новости", "web_search": "auto"},
        ) as resp:
            assert resp.status_code == 200
            for line in resp.iter_lines():
                if line.startswith("data:"):
                    events.append(json.loads(line[5:].strip()))

    assert any(event.get("type") == "token" and event.get("content") == "локальный ответ" for event in events)
    model_used = next(event for event in events if event.get("type") == "model_used")
    assert model_used["engine"] == "local"
    assert model_used["model_name"] == "local-web-search"
