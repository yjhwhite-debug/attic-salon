from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path

import httpx
from PIL import Image

from app.config import Settings
from app.main import create_app


async def test_workspace_security_and_versioning(client: httpx.AsyncClient) -> None:
    room = (
        await client.post(
            "/api/rooms",
            json={"topic": "작업공간 보안 테스트", "max_rounds": 1, "auto_start": False},
        )
    ).json()
    room_id = room["id"]

    # Path traversal and forbidden extensions must be rejected (400)
    bad_names = [
        "../secret.md",
        "sub/nested.md",
        "..\\windows.txt",
        ".env",
        "malware.sh",
        "binary.exe",
        "bad name with spaces.md",
    ]
    for bad in bad_names:
        resp = await client.put(
            f"/api/rooms/{room_id}/workspace",
            json={"filename": bad, "content": "nope", "author_agent": "user"},
        )
        assert resp.status_code == 400, f"Expected 400 for {bad}, got {resp.status_code}"

    # Oversized (>100KB) payload rejected
    huge = await client.put(
        f"/api/rooms/{room_id}/workspace",
        json={"filename": "big.md", "content": "A" * 110000, "author_agent": "user"},
    )
    assert huge.status_code in (400, 422)

    # Valid versioned writes by multiple agents
    v1 = await client.put(
        f"/api/rooms/{room_id}/workspace",
        json={"filename": "plan.md", "content": "# v1 초안", "author_agent": "muse"},
    )
    assert v1.status_code == 200 and v1.json()["version"] == 1

    v2 = await client.put(
        f"/api/rooms/{room_id}/workspace",
        json={"filename": "plan.md", "content": "# v2 검수본", "author_agent": "gemini"},
    )
    assert v2.status_code == 200 and v2.json()["version"] == 2

    versions = await client.get(
        f"/api/rooms/{room_id}/workspace/versions", params={"filename": "plan.md"}
    )
    assert versions.status_code == 200
    assert [v["version"] for v in versions.json()] == [2, 1]

    # Included in full markdown export
    exp = await client.get(f"/api/rooms/{room_id}/export", params={"mode": "full"})
    assert exp.status_code == 200
    assert "## 공용 작업공간 파일 (최신본)" in exp.text
    assert "# v2 검수본" in exp.text


async def test_attachments_image_resize_and_text_extraction(
    client: httpx.AsyncClient,
) -> None:
    room_id = (
        await client.post(
            "/api/rooms",
            json={"topic": "첨부 파일 테스트", "max_rounds": 1, "auto_start": False},
        )
    ).json()["id"]

    # Create a large 2400x1200 PNG in memory and verify auto-resize <= 1600px
    buf = io.BytesIO()
    Image.new("RGB", (2400, 1200), color=(180, 120, 80)).save(buf, format="PNG")
    img_resp = await client.post(
        f"/api/rooms/{room_id}/attachments",
        files={"file": ("diagram.png", buf.getvalue(), "image/png")},
    )
    assert img_resp.status_code == 201
    img_data = img_resp.json()
    assert img_data["is_image"] is True

    dl = await client.get(f"/api/rooms/{room_id}/attachments/{img_data['id']}/file")
    assert dl.status_code == 200
    with Image.open(io.BytesIO(dl.content)) as resized:
        assert max(resized.size) <= 1600

    # Text attachment extracts content
    txt_resp = await client.post(
        f"/api/rooms/{room_id}/attachments",
        files={"file": ("notes.md", "시놀로지 DS216+II 체크리스트".encode("utf-8"), "text/markdown")},
    )
    assert txt_resp.status_code == 201
    assert "체크리스트" in (txt_resp.json()["extracted_preview"] or "")

    # Disallowed executable rejected
    bad_resp = await client.post(
        f"/api/rooms/{room_id}/attachments",
        files={"file": ("script.sh", b"#!/bin/sh\necho hi", "application/x-sh")},
    )
    assert bad_resp.status_code == 400


async def test_mcp_and_pickle_web_bridge_end_to_end(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "data",
        default_turn_cooldown_sec=0.0,
        default_bridge_timeout_sec=15,
        gemini_mode="mock",
        muse_mode="mock",
        pickle_mode="bridge",
    )
    app = create_app(settings, mock_chunk_delay_sec=0.0)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as c:
            info = (await c.get("/api/bridge/info")).json()
            token = info["bridge_token"]
            assert token.startswith("attic_")

            # Unauthorized /mcp must fail with 401
            unauth = await c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
            assert unauth.status_code == 401

            headers = {"Authorization": f"Bearer {token}"}

            # MCP initialize & tools/list
            init_r = await c.post(
                "/mcp",
                headers=headers,
                json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            )
            assert init_r.status_code == 200
            assert init_r.json()["result"]["serverInfo"]["name"] == "attic-salon"

            tools_r = await c.post(
                "/mcp",
                headers=headers,
                json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            )
            tool_names = [t["name"] for t in tools_r.json()["result"]["tools"]]
            assert "submit_agent_reply" in tool_names
            assert "write_workspace_file" in tool_names

            # Start a 2-round hybrid debate (Pickle waits in bridge mode)
            room_id = (
                await c.post(
                    "/api/rooms",
                    json={"topic": "MCP 하이브리드 피클 연동 테스트", "max_rounds": 2, "auto_start": True},
                )
            ).json()["id"]

            # Wait for Round 1 pending turn via MCP tool
            pending = []
            for _ in range(80):
                res = await c.post(
                    "/mcp",
                    headers=headers,
                    json={
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {"name": "list_pending_turns", "arguments": {}},
                    },
                )
                pending = json.loads(res.json()["result"]["content"][0]["text"])
                if pending:
                    break
                await asyncio.sleep(0.02)
            assert len(pending) == 1
            assert pending[0]["room_id"] == room_id
            assert pending[0]["round_no"] == 1

            # Pickle writes a shared workspace file via MCP
            ws_call = await c.post(
                "/mcp",
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "write_workspace_file",
                        "arguments": {
                            "room_id": room_id,
                            "filename": "pickle-checklist.md",
                            "content": "- [x] MCP 연동 검증",
                            "author_agent": "pickle",
                        },
                    },
                },
            )
            assert ws_call.json()["result"]["isError"] is False

            # Pickle submits Round 1 reply via MCP
            sub_call = await c.post(
                "/mcp",
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {
                        "name": "submit_agent_reply",
                        "arguments": {
                            "room_id": room_id,
                            "agent_id": "pickle",
                            "content": "피클 MCP 답변: 체크리스트를 공용 작업공간에 올렸습니다.",
                        },
                    },
                },
            )
            assert sub_call.json()["result"]["isError"] is False

            # Wait for Round 2 pending turn, then answer via /agent/pickle HTML form!
            for _ in range(80):
                st = (await c.get(f"/api/rooms/{room_id}")).json()
                if (
                    st["status"] == "waiting_for_bridge"
                    and st["pending_bridge"]
                    and st["pending_bridge"]["round_no"] == 2
                ):
                    break
                await asyncio.sleep(0.02)

            html_page = await c.get("/agent/pickle", params={"token": token})
            assert html_page.status_code == 200
            assert room_id in html_page.text

            form_post = await c.post(
                "/agent/pickle/reply",
                data={
                    "token": token,
                    "room_id": room_id,
                    "agent_id": "pickle",
                    "content": "피클 웹 브릿지 2라운드 보완 의견입니다.",
                },
            )
            assert form_post.status_code == 200

            # Debate completes to DONE
            for _ in range(100):
                final_room = (await c.get(f"/api/rooms/{room_id}")).json()
                if final_room["status"] == "done":
                    break
                await asyncio.sleep(0.02)
            assert final_room["status"] == "done"
            assert final_room["final_result_md"] is not None

            # Token rotation invalidates old token immediately
            new_info = (await c.post("/api/bridge/rotate-token")).json()
            assert new_info["bridge_token"] != token
            old_check = await c.post(
                "/mcp",
                headers=headers,
                json={"jsonrpc": "2.0", "id": 9, "method": "ping"},
            )
            assert old_check.status_code == 401
            new_check = await c.post(
                "/mcp",
                headers={"Authorization": f"Bearer {new_info['bridge_token']}"},
                json={"jsonrpc": "2.0", "id": 10, "method": "ping"},
            )
            assert new_check.status_code == 200
