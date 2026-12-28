from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from app.config import Settings
from app.main import create_app


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        default_max_rounds=2,
        hard_max_rounds=5,
        default_turn_cooldown_sec=0.0,
        default_bridge_timeout_sec=5,
        gemini_mode="mock",
        muse_mode="mock",
        pickle_mode="mock",
    )


@pytest.fixture
async def client(test_settings: Settings) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(test_settings, mock_chunk_delay_sec=0.0)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as async_client:
            async_client.app = app  # type: ignore[attr-defined]
            yield async_client
