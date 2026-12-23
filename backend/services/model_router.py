from __future__ import annotations

from pathlib import Path
from typing import Any

from ..database import ChatDatabase
from ..gemini_cli_engine import (
    GeminiCLIManager,
    HybridLogicEngine,
    SUPPORTED_API_SERVICE_IDS,
    active_gemini_user_ctx,
)
from ..llama_manager import LlamaServerManager
from ..llm_engine import BaseLLMEngine


class ModelRouter:
    """Единый AI-шлюз (Model Router): локальная llama-server + облачные API-провайдеры."""

    def __init__(
        self,
        *,
        db: ChatDatabase,
        llm: BaseLLMEngine,
        llama_mgr: LlamaServerManager,
        gemini_cli_mgr: GeminiCLIManager,
        gen_queue: Any = None,
    ) -> None:
        self.db = db
        self.llm = llm
        self.llama_mgr = llama_mgr
        self.gemini_cli_mgr = gemini_cli_mgr
        self.gen_queue = gen_queue
        self.logic_llm = HybridLogicEngine(llm, gemini_cli_mgr, gen_queue=gen_queue)

    def bind_user_context(self, user_id: str) -> dict[str, Any]:
        prefs = self.db.get_user_gemini_prefs(user_id)
        svc = str(prefs.get("api_service") or "gemini").strip().lower()
        if svc not in SUPPORTED_API_SERVICE_IDS:
            svc = "gemini"
        secret = self.db.get_active_user_api_secret(
            user_id,
            service=svc,
            secret_id=prefs.get("selected_secret_id", ""),
        )
        ctx = {
            "user_id": user_id,
            "api_service": svc,
            "api_mode": prefs.get("api_mode", "server"),
            "enabled": prefs.get("enabled", True),
            "auto_switch": prefs.get("auto_switch", True),
            "model": prefs.get("model", ""),
            "personal_proxy": prefs.get("personal_proxy", ""),
            "personal_secret_id": secret["id"] if secret else "",
            "personal_secret_label": secret["label"] if secret else "",
            "personal_api_key": secret["api_key"] if secret else "",
        }
        active_gemini_user_ctx.set(ctx)
        return ctx

    async def get_health_summary(self) -> dict[str, Any]:
        engine_info = self.llm.info()
        llama_info = await self.llama_mgr.get_status()
        if llama_info["active_model"]:
            engine_info["model"] = Path(llama_info["active_model"]).name
        return {
            "engine": engine_info,
            "llama": {
                "available": llama_info["available"],
                "status": llama_info["status"],
                "active_model": llama_info["active_model"],
                "error": llama_info["error"],
            },
            "gemini_cli": {
                "enabled": self.gemini_cli_mgr.enabled,
                "active": self.gemini_cli_mgr.is_active(),
                "model": self.gemini_cli_mgr.model,
            },
        }
