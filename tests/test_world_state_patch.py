from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.llm_engine import BaseLLMEngine
from backend.main import create_app
from backend.routers import auth as auth_router
from backend.story_engine import STORY_SUMMARY_MAX_CHARS, append_story_summary


class _SimpleStoryEngine(BaseLLMEngine):
    def load(self) -> None:
        self.is_loaded = True

    async def complete_once(self, messages, **kwargs) -> str:
        return json.dumps(
            {
                "characters": [],
                "current_scene": "Библиотека. У камина горит огонь.",
                "world_setting": "Поместье у озера",
                "protagonist_profile": "Алина, исследовательница",
                "story_summary_append": "Финальное событие хода.",
            },
            ensure_ascii=False,
        )

    async def stream_generate(self, messages, **kwargs):
        yield "*Камин потрескивает.* Спокойный вечер."


def _register_user(client: TestClient, codes: dict[str, str], email: str, password: str = "secret123") -> None:
    r_send = client.post("/api/auth/register/send-code", json={"email": email})
    assert r_send.status_code == 200
    r_reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "code": codes[email]},
    )
    assert r_reg.status_code == 201


def test_append_story_summary_dedup_and_tail_window() -> None:
    # Дедупликация
    s = append_story_summary("Сцена один.\nСцена два.", "Сцена два.")
    assert s == "Сцена один.\nСцена два."

    # Пустое добавление
    assert append_story_summary("База", "   ") == "База"

    # Обрезка по хвосту сохраняет новейшие события и режет по границе строки
    lines = [f"Эпизод номер {i}: герои встретились в зале." for i in range(1, 200)]
    existing = "\n".join(lines)
    addition = "Свежий ключевой финал истории."
    merged = append_story_summary(existing, addition, max_chars=STORY_SUMMARY_MAX_CHARS)
    assert len(merged) <= STORY_SUMMARY_MAX_CHARS
    assert merged.endswith(addition)
    assert merged.startswith("Эпизод номер ")

    # Обрезка по границе слова, если нет переносов строк и точек в начале хвоста
    blob = " ".join(["длинноеслово"] * 80)
    trimmed = append_story_summary(blob, "КОНЕЦ", max_chars=200)
    assert len(trimmed) <= 200
    assert trimmed.endswith("КОНЕЦ")
    assert trimmed.startswith("длинноеслово") or trimmed.startswith("КОНЕЦ")


def test_story_turn_updates_chat_once_atomically(tmp_path: Path, monkeypatch) -> None:
    sent_codes: dict[str, str] = {}

    async def _fake_send_code(_cfg, to_email: str, _purpose: str, code: str) -> dict[str, bool]:
        sent_codes[to_email] = code
        return {"sent": True, "dev_mode": True}

    monkeypatch.setattr(auth_router, "send_verification_code", _fake_send_code)

    cfg = Settings(
        llm_backend="mock",
        model_name="local-mock",
        db_path=tmp_path / "atomic_patch.db",
        encrypt_data_at_rest=True,
    )
    app = create_app(app_settings=cfg, engine=_SimpleStoryEngine(cfg))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.gemini_cli_mgr, "is_active", lambda: False)

    update_calls: list[dict] = []
    orig_update_chat = ctx.db.update_chat

    def _spy_update_chat(chat_id: str, user_id: str, **kwargs):
        update_calls.append(dict(kwargs))
        return orig_update_chat(chat_id, user_id, **kwargs)

    monkeypatch.setattr(ctx.db, "update_chat", _spy_update_chat)

    with TestClient(app) as client:
        _register_user(client, sent_codes, "atomic@example.com")
        chat = client.post(
            "/api/chats",
            json={"title": "Хроника", "story_mode": True, "story_engine_mode": "local_only"},
        ).json()
        cid = chat["id"]

        # Предзаполняем длинной хроникой (>5500 символов), чтобы проверить сохранение нового конца
        long_lines = [f"Старое событие {i}." for i in range(1, 340)]
        orig_update_chat(cid, chat["user_id"], story_summary="\n".join(long_lines))
        update_calls.clear()

        story_events: list[dict] = []
        with client.stream("POST", f"/api/chats/{cid}/messages", json={"content": "*подхожу к камину*"}) as resp:
            assert resp.status_code == 200
            for line in resp.iter_lines():
                if line.startswith("data:"):
                    ev = json.loads(line[5:].strip())
                    if ev["type"] == "story_update":
                        story_events.append(ev)

        assert len(story_events) == 1
        assert len(update_calls) == 1, f"Expected 1 atomic update_chat call, got {len(update_calls)}: {update_calls}"

        ev = story_events[0]
        persisted = ctx.db.get_chat(cid, chat["user_id"])
        assert persisted is not None
        assert ev["current_scene"] == persisted["current_scene"] == "Библиотека. У камина горит огонь."
        assert ev["world_setting"] == persisted["world_setting"] == "Поместье у озера"
        assert ev["protagonist_profile"] == persisted["protagonist_profile"] == "Алина, исследовательница"
        assert ev["story_summary"] == persisted["story_summary"]
        assert persisted["story_summary"].endswith("Финальное событие хода.")
        assert len(persisted["story_summary"]) <= STORY_SUMMARY_MAX_CHARS
