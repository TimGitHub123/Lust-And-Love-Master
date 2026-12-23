from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.queue_manager import GenerationQueue, QueueFullError
from backend.routers import auth as auth_router


def _make_app(tmp_path: Path, **overrides):
    cfg = Settings(
        llm_backend="mock",
        model_name="Qwen/Qwen2.5-7B-Instruct",
        db_path=tmp_path / "test_chats.db",
        **overrides,
    )
    return create_app(app_settings=cfg)


def _register_with_code(client: TestClient, codes: dict[str, str], email: str, password: str) -> None:
    r_send = client.post("/api/auth/register/send-code", json={"email": email})
    assert r_send.status_code == 200
    r_reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "code": codes[email]},
    )
    assert r_reg.status_code == 201


def test_auth_and_user_chat_isolation(tmp_path: Path, monkeypatch) -> None:
    sent_codes: dict[str, str] = {}

    async def _fake_send_code(_cfg, to_email: str, _purpose: str, code: str) -> dict[str, bool]:
        sent_codes[to_email] = code
        return {"sent": True, "dev_mode": True}

    monkeypatch.setattr(auth_router, "send_verification_code", _fake_send_code)

    app = _make_app(tmp_path)
    alice = TestClient(app)
    bob = TestClient(app)

    # Без авторизации доступ к чатам закрыт
    assert alice.get("/api/chats").status_code == 401

    # Регистрация двух разных пользователей по email + 6-значному коду
    _register_with_code(alice, sent_codes, "alice@example.com", "secret123")
    _register_with_code(bob, sent_codes, "bob@example.com", "secret456")

    # Alice создаёт чат и отправляет сообщение
    chat_a = alice.post("/api/chats", json={"title": "Новый чат"}).json()
    tokens: list[str] = []
    with alice.stream(
        "POST",
        f"/api/chats/{chat_a['id']}/messages",
        json={"content": "Привет, Qwen!"},
    ) as stream_resp:
        assert stream_resp.status_code == 200
        for line in stream_resp.iter_lines():
            if line.startswith("data:"):
                ev = json.loads(line[5:].strip())
                if ev["type"] == "token":
                    tokens.append(ev["content"])
    assert "Привет, Qwen!" in "".join(tokens)

    # Bob не видит чаты Alice и не может их открыть/удалить
    assert bob.get("/api/chats").json() == []
    assert bob.get(f"/api/chats/{chat_a['id']}").status_code == 404
    assert bob.delete(f"/api/chats/{chat_a['id']}").status_code == 404

    # Logout сбрасывает сессию
    assert alice.post("/api/auth/logout").status_code == 200
    assert alice.get("/api/chats").status_code == 401


def test_generation_queue_fifo_and_limit() -> None:
    async def _run():
        q = GenerationQueue(max_concurrent=1, max_queue_size=2)

        ok1, w1 = q.enqueue()
        assert ok1 is True and w1 is None

        ok2, w2 = q.enqueue()
        assert ok2 is False and w2 is not None
        assert q.position_of(w2) == 1

        ok3, w3 = q.enqueue()
        assert ok3 is False and w3 is not None
        assert q.position_of(w3) == 2

        # 4-й запрос превышает лимит очереди (max_queue_size=2)
        try:
            q.enqueue()
            assert False, "Должно было выбросить QueueFullError"
        except QueueFullError:
            pass

        # Освобождение слота запускает w2
        q.release()
        await asyncio.wait_for(w2.future, timeout=1.0)
        assert q.position_of(w3) == 1

        # Отмена w3 снимает его с очереди
        q.cancel_waiter(w3)
        assert q.stats()["queued"] == 0
        q.release()
        assert q.stats()["active"] == 0

    asyncio.run(_run())
