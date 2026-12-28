from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.agents.bridge import BridgeCoordinator
from app.agents.registry import AdapterRegistry
from app.auth import SecurityMiddleware, SessionAuthManager, SlidingWindowRateLimiter
from app.config import Settings
from app.db import Database
from app.orchestrator.broadcaster import RoomEventBroadcaster
from app.orchestrator.engine import DebateOrchestrator
from app.routers import (
    agents,
    attachments,
    auth,
    bridge_mcp,
    export,
    health,
    rooms,
    stream,
    workspace,
)


def _find_static_dir() -> Path | None:
    """Locate pre-built frontend/dist for single-container NAS serving."""
    app_file = Path(__file__).resolve()
    candidates = [
        app_file.parents[1] / "static",              # Docker image (/app/static)
        app_file.parents[2] / "frontend" / "dist",   # Local repo dev (attic-salon/frontend/dist)
    ]
    for path in candidates:
        if (path / "index.html").is_file():
            return path
    return None


def create_app(
    settings: Settings | None = None,
    *,
    mock_chunk_delay_sec: float = 0.01,
) -> FastAPI:
    cfg = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        cfg.ensure_dirs()
        db = Database(cfg.db_path)
        await db.connect()
        await db.seed_default_agents(cfg)
        await db.ensure_bridge_token(cfg.bridge_token)
        session_secret = await db.ensure_session_secret()

        bridge = BridgeCoordinator()
        broadcaster = RoomEventBroadcaster()
        registry = AdapterRegistry(
            settings=cfg,
            bridge_coordinator=bridge,
            mock_chunk_delay_sec=mock_chunk_delay_sec,
        )
        orchestrator = DebateOrchestrator(
            db=db,
            settings=cfg,
            registry=registry,
            bridge=bridge,
            broadcaster=broadcaster,
        )
        auth_manager = SessionAuthManager(
            admin_password=cfg.admin_password,
            signing_secret=session_secret,
            ttl_hours=cfg.session_ttl_hours,
        )
        login_limiter = SlidingWindowRateLimiter(
            max_requests=cfg.login_rate_limit_max,
            window_sec=cfg.login_rate_limit_window_sec,
        )
        bridge_limiter = SlidingWindowRateLimiter(
            max_requests=cfg.bridge_rate_limit_max,
            window_sec=cfg.bridge_rate_limit_window_sec,
        )

        app.state.settings = cfg
        app.state.db = db
        app.state.bridge = bridge
        app.state.broadcaster = broadcaster
        app.state.registry = registry
        app.state.orchestrator = orchestrator
        app.state.auth_manager = auth_manager
        app.state.login_limiter = login_limiter
        app.state.bridge_limiter = bridge_limiter

        try:
            yield
        finally:
            await orchestrator.shutdown()
            await db.close()

    app = FastAPI(
        title=cfg.app_name,
        version="1.0.0",
        description="Self-hosted multi-agent debate salon for Synology NAS (Gemini, Meta Muse, Pickle).",
        lifespan=lifespan,
    )

    app.add_middleware(SecurityMiddleware)
    # Allow local Vite dev server during frontend development.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(agents.router)
    app.include_router(rooms.router)
    app.include_router(attachments.router)
    app.include_router(workspace.router)
    app.include_router(export.router)
    app.include_router(bridge_mcp.router)
    app.include_router(stream.router)

    static_dir = _find_static_dir()
    if static_dir is not None:
        assets_dir = static_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        index_file = static_dir / "index.html"

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str) -> FileResponse:
            if (
                full_path.startswith("api/")
                or full_path == "mcp"
                or full_path.startswith("agent/")
            ):
                from fastapi import HTTPException

                raise HTTPException(status_code=404, detail="Endpoint not found.")
            candidate = (static_dir / full_path).resolve()
            if (
                full_path
                and candidate.is_file()
                and static_dir.resolve() in candidate.parents
            ):
                return FileResponse(candidate)
            return FileResponse(index_file)

    return app


app = create_app()
