from __future__ import annotations

import asyncio

import httpx


async def test_health_and_memory_footprint(client: httpx.AsyncClient) -> None:
    resp = await client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["app_name"] == "Attic Salon"
    if body["memory_rss_mb"] is not None:
        # Must easily fit within DS216+II's 256MB Docker memory limit
        assert body["memory_rss_mb"] < 200.0


async def test_agent_mode_switching_api(client: httpx.AsyncClient) -> None:
    resp = await client.get("/api/agents")
    assert resp.status_code == 200
    agents = resp.json()
    assert len(agents) == 3

    upd = await client.put(
        "/api/agents/muse",
        json={
            "mode": "api",
            "model_name": "meta/muse-ember-1.1:free",
            "base_url": "https://openrouter.ai/api/v1",
            "api_key": "sk-or-test-key",
        },
    )
    assert upd.status_code == 200
    data = upd.json()
    assert data["mode"] == "api"
    assert data["has_api_key"] is True
    assert "api_key" not in data


async def test_room_lifecycle_interject_and_followup(
    client: httpx.AsyncClient,
) -> None:
    create_resp = await client.post(
        "/api/rooms",
        json={
            "topic": "홈서버 전력 절감을 위한 스케줄링 전략",
            "max_rounds": 2,
            "auto_start": True,
        },
    )
    assert create_resp.status_code == 201
    room_id = create_resp.json()["id"]

    # Wait for debate completion
    for _ in range(100):
        detail = (await client.get(f"/api/rooms/{room_id}")).json()
        if detail["status"] == "done":
            break
        await asyncio.sleep(0.02)
    assert detail["status"] == "done"
    assert detail["final_result_md"] is not None

    # Search rooms via FTS5
    search = await client.get("/api/rooms", params={"q": "전력"})
    assert search.status_code == 200
    assert any(r["id"] == room_id for r in search.json())

    # Follow-up question triggers another debate cycle
    follow = await client.post(
        f"/api/rooms/{room_id}/followup",
        json={"content": "HDD 절전 모드 유지 조건도 반영해 줘", "max_rounds": 1},
    )
    assert follow.status_code == 200

    for _ in range(100):
        detail2 = (await client.get(f"/api/rooms/{room_id}")).json()
        if detail2["status"] == "done" and detail2["current_round"] == 3:
            break
        await asyncio.sleep(0.02)
    assert detail2["status"] == "done"
    assert detail2["current_round"] == 3

    # Markdown export (summary and full)
    exp_summary = await client.get(
        f"/api/rooms/{room_id}/export", params={"mode": "summary"}
    )
    assert exp_summary.status_code == 200
    assert "text/markdown" in exp_summary.headers["content-type"]
    assert "## 최종 합의 결론" in exp_summary.text
    assert "## 전체 토론 기록" not in exp_summary.text

    exp_full = await client.get(
        f"/api/rooms/{room_id}/export", params={"mode": "full"}
    )
    assert exp_full.status_code == 200
    assert "## 전체 토론 기록" in exp_full.text
    assert "Round 1" in exp_full.text
