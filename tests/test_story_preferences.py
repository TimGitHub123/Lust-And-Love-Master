from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.gemini_cli_engine import active_gemini_user_ctx
from backend.main import create_app
from backend.routers.deps import SESSION_COOKIE
from backend.services.world_state_worker import WorldStateWorker


@pytest.fixture
def account(tmp_path: Path):
    cfg = Settings(llm_backend="mock", db_path=tmp_path / "chat.db", encrypt_data_at_rest=False)
    app = create_app(app_settings=cfg)
    ctx = app.state.ctx
    user_id = ctx.db.create_user("story@example.com", "password")["id"]
    client = TestClient(app)
    client.cookies.set(SESSION_COOKIE, ctx.db.create_session(user_id))
    try:
        yield client, ctx, user_id
    finally:
        client.close()


def test_mock_login_skips_local_model_activation(account, monkeypatch) -> None:
    client, ctx, _ = account
    activate = AsyncMock()
    monkeypatch.setattr(ctx.llama_mgr, "ensure_user_model", activate)
    response = client.post("/api/llama/activate-user-model")
    assert response.status_code == 200
    assert response.json() == {"switched": False, "reason": "mock_backend"}
    activate.assert_not_awaited()


def test_story_creation_keeps_selected_orientation(account) -> None:
    client, _, _ = account
    created = client.post("/api/chats", json={"story_mode": True, "protagonist_orientation": "women"})
    assert created.status_code == 201
    chat = created.json()
    assert chat["protagonist_orientation"] == "women"
    assert client.get(f"/api/chats/{chat['id']}").json()["protagonist_orientation"] == "women"


def test_switching_provider_resets_only_the_selected_runtime(account) -> None:
    client, ctx, user_id = account
    for service in ("gemini", "groq"):
        ctx.db.add_user_api_secret(user_id, service=service, api_key=f"test-key-{service}-example")
    ctx.db.update_user_gemini_prefs(user_id, api_mode="personal", api_service="gemini")
    manager = ctx.gemini_cli_mgr
    token = active_gemini_user_ctx.set(None)
    try:
        ctx.bind_user_gemini_context(user_id)
        manager.runtime_engine = "local"
        manager.last_error = "Previous provider unavailable"

        updated = client.patch("/api/gemini-cli/settings", json={"api_service": "groq"})
        assert updated.status_code == 200
        assert updated.json()["api_service"] == "groq"
        assert updated.json()["runtime_engine"] == "gemini"
        assert updated.json()["last_error"] == ""
        assert manager.runtime_engine == "local"
        assert manager.last_error == "Previous provider unavailable"
    finally:
        active_gemini_user_ctx.reset(token)


def test_switching_provider_rejects_an_unrelated_selection(account) -> None:
    client, ctx, user_id = account
    wrong = ctx.db.add_user_api_secret(user_id, service="gemini", api_key="test-key-gemini-a")
    current = ctx.db.add_user_api_secret(user_id, service="gemini", api_key="test-key-gemini-b")
    before = ctx.db.get_user_gemini_prefs(user_id)
    updated = client.patch(
        "/api/gemini-cli/settings",
        json={"api_service": "groq", "api_mode": "personal", "selected_secret_id": wrong["id"]},
    )
    assert updated.status_code == 400
    assert ctx.db.get_user_gemini_prefs(user_id) == before
    assert ctx.db.get_active_user_api_secret(user_id, service="gemini")["id"] == current["id"]


def _job(tracking: bool = True) -> dict:
    return {
        "chat_id": "story",
        "user_id": "user",
        "chat": {"story_tracker": tracking},
        "characters": [{"name": "Алина"}],
        "user_text": "Вхожу",
        "assistant_text": "В гостиной тихо.",
        "world_graph": {"locations": []},
    }


def test_disabled_tracking_skips_both_analysis_entry_points(monkeypatch) -> None:
    async def run() -> None:
        worker = WorldStateWorker(db=None, logic_llm=None)
        monkeypatch.setattr(worker, "start", lambda: pytest.fail("The tracker must stay idle"))
        job = _job(tracking=False)
        result = await worker.run_turn_analysis(**job)
        worker.enqueue_turn_analysis(**job)
        assert result["turn_updates"] == {}
        assert result["chat_patch"] == {}
        for field in ("chat", "characters", "world_graph"):
            assert result[field] == job[field]
        assert worker.stats()["queued"] == 0

    asyncio.run(run())


def test_disabled_tracking_keeps_the_reply_without_world_updates(account, monkeypatch) -> None:
    client, ctx, _ = account
    chat = client.post(
        "/api/chats",
        json={"story_mode": True, "story_engine_mode": "local_only", "story_tracker": False},
    ).json()
    chat_id = chat["id"]
    for i in range(28):
        ctx.db.add_message(chat_id, "user" if i % 2 == 0 else "assistant", f"Реплика {i}")

    async def stream(*args, **kwargs):
        yield "За окном стемнело."

    analyze = AsyncMock(return_value={})
    summarize = AsyncMock(return_value="Сжатая хроника")
    monkeypatch.setattr(ctx.llm, "stream_generate", stream)
    monkeypatch.setattr(ctx.world_worker, "run_turn_analysis", analyze)
    monkeypatch.setattr(ctx.logic_llm, "complete_once", summarize)
    response = client.post(f"/api/chats/{chat_id}/messages", json={"content": "*смотрю в окно*"})
    assert response.status_code == 200
    events = [json.loads(line[5:]) for line in response.iter_lines() if line.startswith("data:")]
    assert events[-1]["type"] == "done"
    assert events[-1]["assistant_message"]["content"] == "За окном стемнело."
    assert not any(event["type"] == "story_update" for event in events)
    analyze.assert_not_awaited()
    summarize.assert_not_awaited()
    assert ctx.db.list_story_snapshots(chat_id) == []


def test_worker_shutdown_cancels_running_and_queued_analyses(monkeypatch) -> None:
    async def run() -> None:
        worker = WorldStateWorker(db=None, logic_llm=None, concurrency=1)
        running = asyncio.Event()

        async def hold_until_cancelled(job):
            running.set()
            await asyncio.Event().wait()

        monkeypatch.setattr(worker, "_execute_job", hold_until_cancelled)
        active = asyncio.create_task(worker.run_turn_analysis(**_job()))
        await asyncio.wait_for(running.wait(), timeout=1)
        queued = asyncio.create_task(worker.run_turn_analysis(**_job()))
        worker.enqueue_turn_analysis(**_job())
        await asyncio.sleep(0)
        assert worker.stats()["queued"] == 2
        await worker.stop()
        await asyncio.sleep(0)
        assert active.cancelled() and queued.cancelled()
        assert worker.stats()["queued"] == worker.stats()["running"] == 0
        assert worker.stats()["workers"] == 0

    asyncio.run(run())
