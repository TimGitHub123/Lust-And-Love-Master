from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx

from backend.gemini_cli_engine import GeminiCLIManager, active_gemini_user_ctx


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict[str, Any], headers: dict[str, str] | None = None) -> None:
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}
        self.text = str(payload)

    def json(self) -> dict[str, Any]:
        return self._payload


class _FakeAsyncClient:
    def __init__(self, key_handler, *args, **kwargs) -> None:
        self._key_handler = key_handler

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def post(self, url: str, headers: dict[str, str] | None = None, json: dict[str, Any] | None = None):
        api_key = (headers or {}).get("x-goog-api-key", "")
        return self._key_handler(url, api_key, json or {})


def _make_ctx(user_id: str, api_key: str, *, api_mode: str = "personal", service: str = "gemini", auto_switch: bool = False):
    return {
        "user_id": user_id,
        "api_service": service,
        "api_mode": api_mode,
        "enabled": True,
        "auto_switch": auto_switch,
        "model": "gemini-4-hydrogen",
        "personal_proxy": "",
        "personal_secret_id": f"sec_{user_id}",
        "personal_secret_label": "Personal",
        "personal_api_key": api_key,
    }


def test_personal_api_keys_have_isolated_health_and_runtime_state(tmp_path: Path, monkeypatch) -> None:
    mgr = GeminiCLIManager(tmp_path / "gemini_cli_settings.json")
    key_alice = "AIzaSyAlicePersonalKey123456789"
    key_bob = "AIzaSyBobPersonalKey98765432100"

    def _handler(_url: str, api_key: str, _payload: dict[str, Any]) -> _FakeResponse:
        if api_key == key_alice:
            return _FakeResponse(
                429,
                {"error": {"message": "Quota exceeded"}},
                headers={"retry-after": "120"},
            )
        return _FakeResponse(
            200,
            {
                "candidates": [{"content": {"parts": [{"text": "OK from Bob"}]}}],
                "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 3, "totalTokenCount": 8},
            },
        )

    monkeypatch.setattr(
        "backend.gemini_cli_engine._build_httpx_client",
        lambda timeout, proxy: _FakeAsyncClient(_handler),
    )

    async def _run():
        # Alice получает 429 и помечает свой скоуп как local
        t_a = active_gemini_user_ctx.set(_make_ctx("alice", key_alice))
        try:
            try:
                await mgr.complete_messages([{"role": "user", "content": "hi"}], allow_failover=False)
                raise AssertionError("Expected 429 error for Alice")
            except RuntimeError as exc:
                assert getattr(exc, "status_code", 0) == 429
            mgr.runtime_engine = "local"
            mgr.last_error = "Alice rate limited"
            st_a = mgr.get_status()
            h_a = mgr.get_model_health("gemini-4-hydrogen")
        finally:
            active_gemini_user_ctx.reset(t_a)

        assert st_a["runtime_engine"] == "local"
        assert st_a["last_error"] == "Alice rate limited"
        assert h_a["status"] == "busy"
        assert h_a["cooldown_seconds"] > 0

        # Bob с другим личным ключом видит абсолютно чистое состояние и успешно отвечает
        t_b = active_gemini_user_ctx.set(_make_ctx("bob", key_bob))
        try:
            st_b_before = mgr.get_status()
            h_b_before = mgr.get_model_health("gemini-4-hydrogen")
            reply_b = await mgr.complete_messages([{"role": "user", "content": "hi"}], allow_failover=False)
            st_b_after = mgr.get_status()
            u_b = mgr.get_model_usage("gemini-4-hydrogen")
        finally:
            active_gemini_user_ctx.reset(t_b)

        assert st_b_before["runtime_engine"] == "gemini"
        assert st_b_before["last_error"] == ""
        assert h_b_before["status"] == "unknown"
        assert h_b_before["cooldown_seconds"] == 0
        assert reply_b == "OK from Bob"
        assert st_b_after["runtime_engine"] == "gemini"
        assert u_b["rpd_used"] == 1
        assert u_b["total_tokens_today"] == 8

        # Смена ключа внутри аккаунта Alice также даёт чистый скоуп
        key_alice_2 = "AIzaSyAliceSecondKey0000000000"
        t_a2 = active_gemini_user_ctx.set(_make_ctx("alice", key_alice_2))
        try:
            assert mgr.runtime_engine == "gemini"
            assert mgr.last_error == ""
            assert mgr.get_model_health("gemini-4-hydrogen")["cooldown_seconds"] == 0
            assert mgr.get_model_usage("gemini-4-hydrogen")["rpd_used"] == 0
        finally:
            active_gemini_user_ctx.reset(t_a2)

        # Проверяем, что сырой API-ключ никогда не пишется в файл статистики
        raw_stats = (tmp_path / "api_usage_stats.json").read_text(encoding="utf-8")
        assert key_alice not in raw_stats
        assert key_bob not in raw_stats
        assert "::" in raw_stats

    asyncio.run(_run())


def test_shared_server_key_shares_cooldown_and_usage(tmp_path: Path, monkeypatch) -> None:
    server_key = "AIzaSySharedServerKey1234567890"
    monkeypatch.setenv("SERVER_GEMINI_API_KEY", server_key)
    mgr = GeminiCLIManager(tmp_path / "gemini_cli_settings.json")

    def _handler(_url: str, _api_key: str, _payload: dict[str, Any]) -> _FakeResponse:
        return _FakeResponse(429, {"error": {"message": "Rate limit"}}, headers={"retry-after": "90"})

    monkeypatch.setattr(
        "backend.gemini_cli_engine._build_httpx_client",
        lambda timeout, proxy: _FakeAsyncClient(_handler),
    )

    async def _run():
        ctx_u1 = {
            "user_id": "u1",
            "api_service": "gemini",
            "api_mode": "server",
            "enabled": True,
            "auto_switch": False,
            "model": "gemini-4-hydrogen",
        }
        ctx_u2 = {**ctx_u1, "user_id": "u2"}

        t1 = active_gemini_user_ctx.set(ctx_u1)
        try:
            try:
                await mgr.complete_messages([{"role": "user", "content": "hi"}], allow_failover=False)
            except RuntimeError:
                pass
        finally:
            active_gemini_user_ctx.reset(t1)

        t2 = active_gemini_user_ctx.set(ctx_u2)
        try:
            h2 = mgr.get_model_health("gemini-4-hydrogen")
            u2 = mgr.get_model_usage("gemini-4-hydrogen")
            assert h2["status"] == "busy"
            assert h2["cooldown_seconds"] > 0
            assert u2["rate_limit_hits_today"] == 1
        finally:
            active_gemini_user_ctx.reset(t2)

    asyncio.run(_run())


def test_server_proxy_reset_is_limited_to_selected_service_scope(tmp_path: Path, monkeypatch) -> None:
    gemini_key = "AIzaSyGeminiServerKey1234567890"
    groq_key = "gsk_GroqServerKey1234567890"
    monkeypatch.setenv("SERVER_GEMINI_API_KEY", gemini_key)
    mgr = GeminiCLIManager(tmp_path / "gemini_cli_settings.json")

    mgr._record_rate_limit("gemini-4-hydrogen", 90, service="gemini", api_key=gemini_key)
    mgr._record_rate_limit("llama-3.1-8b-instant", 90, service="groq", api_key=groq_key)
    assert mgr.get_model_health("gemini-4-hydrogen", service="gemini", api_key=gemini_key)["cooldown_seconds"] > 0
    assert mgr.get_model_health("llama-3.1-8b-instant", service="groq", api_key=groq_key)["cooldown_seconds"] > 0

    mgr.set_server_proxy("gemini", "http://127.0.0.1:8080")

    assert mgr.get_model_health("gemini-4-hydrogen", service="gemini", api_key=gemini_key)["cooldown_seconds"] == 0
    assert mgr.get_model_health("llama-3.1-8b-instant", service="groq", api_key=groq_key)["cooldown_seconds"] > 0
