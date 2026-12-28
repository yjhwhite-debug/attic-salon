from __future__ import annotations

from pathlib import Path

import httpx

from app.config import Settings
from app.main import create_app


async def test_auth_disabled_by_default(client: httpx.AsyncClient) -> None:
    st = await client.get("/api/auth/status")
    assert st.status_code == 200
    assert st.json() == {"auth_enabled": False, "authenticated": True}
    assert (await client.get("/api/rooms")).status_code == 200


async def test_admin_auth_cookie_and_login_rate_limit(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "data",
        admin_password="my-super-secret-nas-pw",
        login_rate_limit_max=3,
        login_rate_limit_window_sec=60,
    )
    app = create_app(settings, mock_chunk_delay_sec=0.0)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as c:
            # Public endpoints still work
            assert (await c.get("/api/health")).status_code == 200
            st = (await c.get("/api/auth/status")).json()
            assert st == {"auth_enabled": True, "authenticated": False}

            # Admin APIs require cookie
            assert (await c.get("/api/rooms")).status_code == 401
            assert (await c.get("/api/agents")).status_code == 401
            assert (await c.get("/api/bridge/info")).status_code == 401

            # Wrong password fails
            bad = await c.post("/api/auth/login", json={"password": "wrong-password"})
            assert bad.status_code == 401

            # Correct password issues HttpOnly session cookie
            ok = await c.post(
                "/api/auth/login", json={"password": "my-super-secret-nas-pw"}
            )
            assert ok.status_code == 200
            assert "attic_session" in ok.cookies

            # Authenticated requests succeed
            assert (await c.get("/api/rooms")).status_code == 200
            assert (await c.get("/api/bridge/info")).status_code == 200
            assert (await c.get("/api/auth/status")).json()["authenticated"] is True

            # Logout clears access
            assert (await c.post("/api/auth/logout")).status_code == 200
            c.cookies.clear()
            assert (await c.get("/api/rooms")).status_code == 401

            # Exceeding login_rate_limit_max (3 total attempts in this window: 1 bad + 1 ok already used)
            assert (await c.post("/api/auth/login", json={"password": "x"})).status_code == 401
            limited = await c.post("/api/auth/login", json={"password": "x"})
            assert limited.status_code == 429


async def test_bridge_endpoint_rate_limit(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "data",
        bridge_token="attic_test_token_123",
        bridge_rate_limit_max=5,
        bridge_rate_limit_window_sec=60,
    )
    app = create_app(settings, mock_chunk_delay_sec=0.0)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as c:
            headers = {"Authorization": "Bearer attic_test_token_123"}
            for i in range(5):
                r = await c.post(
                    "/mcp",
                    headers=headers,
                    json={"jsonrpc": "2.0", "id": i, "method": "ping"},
                )
                assert r.status_code == 200

            # 6th request within 60s window hits 429
            blocked = await c.post(
                "/mcp",
                headers=headers,
                json={"jsonrpc": "2.0", "id": 99, "method": "ping"},
            )
            assert blocked.status_code == 429
