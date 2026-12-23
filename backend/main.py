from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings, settings
from .database import ChatDatabase
from .gemini_cli_engine import GeminiCLIManager
from .llama_manager import LlamaServerManager
from .llm_engine import BaseLLMEngine, create_engine
from .queue_manager import GenerationQueue
from .routers import (
    AppContext,
    build_auth_router,
    build_chats_router,
    build_models_router,
    build_story_router,
    build_world_graph_router,
)
from .routers.deps import is_https
from .services import ImageGenManager, ModelRouter, VideoGenManager, WorldStateWorker
from .version import APP_VERSION

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


def create_app(
    app_settings: Settings | None = None,
    engine: BaseLLMEngine | None = None,
) -> FastAPI:
    cfg = app_settings or settings
    db = ChatDatabase(cfg.db_path)
    llm = engine or create_engine(cfg)
    gen_queue = GenerationQueue(
        max_concurrent=cfg.max_concurrent_generations,
        max_queue_size=cfg.max_queue_size,
    )
    llama_mgr = LlamaServerManager(cfg, db)
    gemini_cli_mgr = GeminiCLIManager(cfg.db_path.parent / "gemini_cli_settings.json")
    model_router = ModelRouter(
        db=db,
        llm=llm,
        llama_mgr=llama_mgr,
        gemini_cli_mgr=gemini_cli_mgr,
        gen_queue=gen_queue,
    )
    world_worker = WorldStateWorker(db=db, logic_llm=model_router.logic_llm, concurrency=2)
    project_root = Path(__file__).resolve().parent.parent
    image_gen_mgr = ImageGenManager(
        project_root=project_root,
        data_dir=cfg.db_path.parent,
        llama_mgr=llama_mgr,
        gen_queue=gen_queue,
    )
    video_gen_mgr = VideoGenManager(
        image_gen_mgr=image_gen_mgr,
        data_dir=cfg.db_path.parent,
    )

    if cfg.admin_username and cfg.admin_password:
        db.ensure_user(cfg.admin_username, cfg.admin_password)

    ctx = AppContext(
        cfg=cfg,
        db=db,
        llm=llm,
        gen_queue=gen_queue,
        llama_mgr=llama_mgr,
        gemini_cli_mgr=gemini_cli_mgr,
        model_router=model_router,
        world_worker=world_worker,
        image_gen_mgr=image_gen_mgr,
        video_gen_mgr=video_gen_mgr,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if cfg.preload_model:
            await asyncio.to_thread(llm.load)
        world_worker.start()
        autostart_task: asyncio.Task[None] | None = None
        if cfg.llm_backend == "openai_compat" and cfg.llama_autostart:
            autostart_task = asyncio.create_task(llama_mgr.autostart())
        gemini_probe_task = asyncio.create_task(gemini_cli_mgr.run_auto_probe_loop(60.0))
        try:
            yield
        finally:
            if not gemini_probe_task.done():
                gemini_probe_task.cancel()
            if autostart_task and not autostart_task.done():
                autostart_task.cancel()

            async def _safe_stop(coro, timeout_s: float = 3.0) -> None:
                try:
                    await asyncio.wait_for(coro, timeout=timeout_s)
                except Exception:
                    pass

            await asyncio.gather(
                _safe_stop(world_worker.stop(), 2.5),
                _safe_stop(image_gen_mgr.stop(fast=True), 3.0),
                _safe_stop(asyncio.to_thread(llama_mgr.stop_sync), 3.0),
                return_exceptions=True,
            )

    app = FastAPI(
        title="Lust & Love Master (Modular Monolith + Hybrid AI)",
        version=APP_VERSION,
        lifespan=lifespan,
    )
    app.state.ctx = ctx

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            f"http://127.0.0.1:{cfg.port}",
            f"http://localhost:{cfg.port}",
            "http://127.0.0.1:8000",
            "http://localhost:8000",
        ],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization"],
    )

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Server-Time"] = str(int(time.time() * 1000))
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if is_https(request):
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response

    # Mount domain routers
    app.include_router(build_auth_router(ctx))
    app.include_router(build_models_router(ctx))
    app.include_router(build_chats_router(ctx))
    app.include_router(build_world_graph_router(ctx))
    app.include_router(build_story_router(ctx))

    if FRONTEND_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

        @app.get("/", include_in_schema=False)
        async def serve_index() -> FileResponse:
            return FileResponse(Path(FRONTEND_DIR) / "index.html")

    return app


app = create_app()
