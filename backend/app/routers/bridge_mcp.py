from __future__ import annotations

import html
import json
import secrets
from typing import Any

from fastapi import APIRouter, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse

from app.models import BridgeInfoResponse, BridgeReplyRequest, DebateEvent
from app.services.workspace import (
    WorkspaceSecurityError,
    validate_workspace_filename,
    write_workspace_file,
)

router = APIRouter(tags=["bridge-mcp"])


def _extract_bearer(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


async def _verify_bridge_token(request: Request, query_token: str | None = None) -> None:
    db = request.app.state.db
    expected = await db.get_setting("bridge_token")
    if not expected:
        raise HTTPException(status_code=503, detail="Bridge token is not initialized.")
    provided = _extract_bearer(request) or (query_token or "").strip()
    if not provided or not secrets.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing bridge token.")


# =====================================================================
# 1. Admin Bridge Info & Token Rotation (for Attic Salon UI)
# =====================================================================


@router.get("/api/bridge/info", response_model=BridgeInfoResponse)
async def get_bridge_info(request: Request) -> BridgeInfoResponse:
    db = request.app.state.db
    bridge = request.app.state.bridge
    token = await db.get_setting("bridge_token") or ""
    return BridgeInfoResponse(
        bridge_token=token,
        mcp_path="/mcp",
        pickle_web_path="/agent/pickle",
        pending_rooms=bridge.list_all_pending(),
    )


@router.post("/api/bridge/rotate-token", response_model=BridgeInfoResponse)
async def rotate_bridge_token(request: Request) -> BridgeInfoResponse:
    db = request.app.state.db
    bridge = request.app.state.bridge
    token = await db.rotate_bridge_token()
    return BridgeInfoResponse(
        bridge_token=token,
        mcp_path="/mcp",
        pickle_web_path="/agent/pickle",
        pending_rooms=bridge.list_all_pending(),
    )


# =====================================================================
# 2. Scoped REST Bridge API (/api/v1/bridge/*) — Bearer Token Auth
# =====================================================================


@router.get("/api/v1/bridge/pending")
async def bridge_list_pending(
    request: Request, token: str | None = Query(default=None)
) -> dict[str, Any]:
    await _verify_bridge_token(request, token)
    bridge = request.app.state.bridge
    return {"pending": [p.model_dump() for p in bridge.list_all_pending()]}


@router.post("/api/v1/bridge/reply")
async def bridge_post_reply(
    request: Request,
    payload: dict[str, Any],
    token: str | None = Query(default=None),
) -> dict[str, Any]:
    await _verify_bridge_token(request, token)
    room_id = str(payload.get("room_id", "")).strip()
    agent_id = str(payload.get("agent_id", "pickle")).strip() or "pickle"
    content = str(payload.get("content", "")).strip()
    if not room_id or not content:
        raise HTTPException(
            status_code=400, detail="Both 'room_id' and 'content' are required."
        )
    orchestrator = request.app.state.orchestrator
    ok = await orchestrator.submit_bridge_reply(room_id, agent_id, content)
    if not ok:
        raise HTTPException(
            status_code=409,
            detail=f"No pending bridge turn for agent '{agent_id}' in room '{room_id}'.",
        )
    return {"ok": True, "room_id": room_id, "agent_id": agent_id}


# =====================================================================
# 3. Ultra-Light Dedicated Web Bridge (/agent/pickle) — Zero-JS HTML
#    Designed for Pickle's cloud browser or minimal headless agents
# =====================================================================


@router.get("/agent/pickle", response_class=HTMLResponse)
async def pickle_web_bridge_page(
    request: Request, token: str | None = Query(default=None)
) -> HTMLResponse:
    await _verify_bridge_token(request, token)
    db = request.app.state.db
    bridge = request.app.state.bridge
    active_token = await db.get_setting("bridge_token") or ""
    pending_list = bridge.list_all_pending()

    sections: list[str] = []
    if not pending_list:
        sections.append(
            "<section class='card'><h2>대기 중인 토론 턴이 없습니다</h2>"
            "<p>현재 피클(Pickle)의 답변을 기다리는 토론방이 없습니다. 잠시 후 새로고침하세요.</p></section>"
        )
    else:
        for pending in pending_list:
            room = await db.get_room(pending.room_id)
            title = html.escape(room.title if room else pending.room_id)
            prompt_esc = html.escape(pending.prompt_text)
            room_id_esc = html.escape(pending.room_id)
            agent_id_esc = html.escape(pending.agent_id)
            token_esc = html.escape(active_token)
            sections.append(
                f"""
                <section class="card">
                  <h2>{title} (Round {pending.round_no} · {html.escape(pending.phase.value)})</h2>
                  <p class="meta">room_id: <code>{room_id_esc}</code> | agent: <code>{agent_id_esc}</code></p>
                  <pre class="prompt">{prompt_esc}</pre>
                  <form method="post" action="/agent/pickle/reply">
                    <input type="hidden" name="token" value="{token_esc}" />
                    <input type="hidden" name="room_id" value="{room_id_esc}" />
                    <input type="hidden" name="agent_id" value="{agent_id_esc}" />
                    <label for="reply-{room_id_esc}"><strong>피클 답변 입력</strong></label>
                    <textarea id="reply-{room_id_esc}" name="content" rows="6" required
                      placeholder="토론에 대한 피클의 의견을 입력하세요..."></textarea>
                    <button type="submit">답변 제출</button>
                  </form>
                </section>
                """
            )

    page = f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Attic Salon — Pickle Bridge</title>
  <style>
    body {{ font-family: sans-serif; max-width: 760px; margin: 24px auto; padding: 0 16px; background: #f8f5ef; color: #241e18; }}
    .card {{ background: #fffdf9; border: 1px solid #dfd7cb; border-radius: 10px; padding: 18px; margin-bottom: 16px; }}
    .meta {{ font-size: 0.85rem; color: #6a5f53; }}
    pre.prompt {{ white-space: pre-wrap; background: #f3eee5; padding: 12px; border-radius: 8px; font-size: 0.85rem; overflow-x: auto; }}
    textarea {{ width: 100%; box-sizing: border-box; margin: 8px 0 12px; padding: 10px; border: 1px solid #c6bba9; border-radius: 8px; font-size: 0.95rem; }}
    button {{ background: #a84d2c; color: #fff; border: none; padding: 10px 18px; border-radius: 8px; font-size: 0.95rem; cursor: pointer; }}
  </style>
</head>
<body>
  <h1>Attic Salon · Pickle 전용 브릿지</h1>
  {''.join(sections)}
</body>
</html>"""
    return HTMLResponse(content=page)


@router.post("/agent/pickle/reply", response_class=HTMLResponse)
async def pickle_web_bridge_submit(
    request: Request,
    token: str = Form(...),
    room_id: str = Form(...),
    agent_id: str = Form(default="pickle"),
    content: str = Form(...),
) -> HTMLResponse:
    await _verify_bridge_token(request, token)
    orchestrator = request.app.state.orchestrator
    ok = await orchestrator.submit_bridge_reply(room_id, agent_id, content)
    if not ok:
        return HTMLResponse(
            content=(
                "<!doctype html><html lang='ko'><meta charset='utf-8'><body>"
                "<h2>제출 실패</h2><p>이미 응답이 완료되었거나 대기 중인 턴이 없습니다.</p>"
                f"<a href='/agent/pickle?token={html.escape(token)}'>돌아가기</a>"
                "</body></html>"
            ),
            status_code=409,
        )
    return HTMLResponse(
        content=(
            "<!doctype html><html lang='ko'><meta charset='utf-8'><body>"
            "<h2>피클 답변이 성공적으로 전달되었습니다!</h2>"
            "<p>Attic Salon 토론이 다음 단계로 자동 진행됩니다.</p>"
            f"<a href='/agent/pickle?token={html.escape(token)}'>대기 목록으로 돌아가기</a>"
            "</body></html>"
        )
    )


# =====================================================================
# 4. Standard Streamable HTTP MCP Endpoint (/mcp) — JSON-RPC 2.0
# =====================================================================

MCP_TOOLS = [
    {
        "name": "list_pending_turns",
        "description": "List Attic Salon debate rooms currently waiting for an external bridge agent reply.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_debate_context",
        "description": "Read a debate room's topic, recent messages, attachment summaries, workspace filenames, and pending prompt.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "room_id": {"type": "string", "description": "Target room ID"}
            },
            "required": ["room_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "submit_agent_reply",
        "description": "Submit a bridge agent's reply (e.g., Pickle) to advance the active debate round.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "room_id": {"type": "string", "description": "Target room ID"},
                "agent_id": {
                    "type": "string",
                    "description": "Agent ID (default: pickle)",
                    "default": "pickle",
                },
                "content": {"type": "string", "description": "Reply text in Markdown"},
            },
            "required": ["room_id", "content"],
            "additionalProperties": False,
        },
    },
    {
        "name": "read_workspace_file",
        "description": "Read the latest (or specific) version of a shared workspace file in a room.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "room_id": {"type": "string"},
                "filename": {"type": "string"},
                "version": {"type": "integer", "minimum": 1},
            },
            "required": ["room_id", "filename"],
            "additionalProperties": False,
        },
    },
    {
        "name": "write_workspace_file",
        "description": "Create or update a versioned shared workspace file (whitelisted text/code extensions, <= 100KB).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "room_id": {"type": "string"},
                "filename": {"type": "string"},
                "content": {"type": "string"},
                "author_agent": {"type": "string", "default": "pickle"},
            },
            "required": ["room_id", "filename", "content"],
            "additionalProperties": False,
        },
    },
]


def _rpc_ok(req_id: Any, result: Any) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": req_id, "result": result})


def _rpc_err(req_id: Any, code: int, message: str) -> JSONResponse:
    return JSONResponse(
        {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}
    )


def _tool_result(payload: Any, is_error: bool = False) -> dict[str, Any]:
    text = (
        payload
        if isinstance(payload, str)
        else json.dumps(payload, ensure_ascii=False, indent=2)
    )
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


@router.post("/mcp")
async def mcp_jsonrpc_endpoint(request: Request) -> JSONResponse:
    await _verify_bridge_token(request)
    try:
        body = await request.json()
    except Exception:
        return _rpc_err(None, -32700, "Parse error: invalid JSON")

    req_id = body.get("id")
    method = body.get("method", "")
    params = body.get("params") or {}

    if method == "initialize":
        return _rpc_ok(
            req_id,
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "attic-salon", "version": "0.3.0"},
            },
        )

    if method == "notifications/initialized":
        return JSONResponse(status_code=202, content={"ok": True})

    if method == "ping":
        return _rpc_ok(req_id, {})

    if method == "tools/list":
        return _rpc_ok(req_id, {"tools": MCP_TOOLS})

    if method == "tools/call":
        tool_name = params.get("name", "")
        args = params.get("arguments") or {}
        result = await _dispatch_mcp_tool(request, tool_name, args)
        return _rpc_ok(req_id, result)

    return _rpc_err(req_id, -32601, f"Method not found: {method}")


async def _dispatch_mcp_tool(
    request: Request, tool_name: str, args: dict[str, Any]
) -> dict[str, Any]:
    db = request.app.state.db
    settings = request.app.state.settings
    bridge = request.app.state.bridge
    orchestrator = request.app.state.orchestrator
    broadcaster = request.app.state.broadcaster

    if tool_name == "list_pending_turns":
        return _tool_result([p.model_dump() for p in bridge.list_all_pending()])

    if tool_name == "get_debate_context":
        room_id = str(args.get("room_id", "")).strip()
        room = await db.get_room(room_id)
        if room is None:
            return _tool_result(f"Room '{room_id}' not found.", is_error=True)
        msgs = await db.list_messages(room_id)
        atts = await db.list_attachments(room_id)
        ws = await db.list_workspace_latest(room_id)
        pending = bridge.get_pending(room_id)
        return _tool_result(
            {
                "room": room.model_dump(),
                "pending_turn": pending.model_dump() if pending else None,
                "messages": [m.model_dump() for m in msgs[-20:]],
                "attachments": [
                    {
                        "id": a["id"],
                        "filename": a["filename"],
                        "mime_type": a["mime_type"],
                        "extracted_preview": (a.get("extracted_text") or "")[:500],
                    }
                    for a in atts
                ],
                "workspace_files": [
                    {
                        "filename": f["filename"],
                        "version": f["version"],
                        "author_agent": f["author_agent"],
                    }
                    for f in ws
                ],
            }
        )

    if tool_name == "submit_agent_reply":
        room_id = str(args.get("room_id", "")).strip()
        agent_id = str(args.get("agent_id", "pickle")).strip() or "pickle"
        content = str(args.get("content", "")).strip()
        if not room_id or not content:
            return _tool_result("room_id and content are required.", is_error=True)
        ok = await orchestrator.submit_bridge_reply(room_id, agent_id, content)
        if not ok:
            return _tool_result(
                f"No pending bridge turn for '{agent_id}' in room '{room_id}'.",
                is_error=True,
            )
        return _tool_result({"ok": True, "room_id": room_id, "agent_id": agent_id})

    if tool_name == "read_workspace_file":
        room_id = str(args.get("room_id", "")).strip()
        filename = str(args.get("filename", "")).strip()
        version = args.get("version")
        try:
            safe_name = validate_workspace_filename(filename)
        except WorkspaceSecurityError as exc:
            return _tool_result(str(exc), is_error=True)
        row = await db.get_workspace_file(room_id, safe_name, version=version)
        if row is None:
            return _tool_result(f"File '{safe_name}' not found.", is_error=True)
        return _tool_result(row)

    if tool_name == "write_workspace_file":
        room_id = str(args.get("room_id", "")).strip()
        if await db.get_room(room_id) is None:
            return _tool_result(f"Room '{room_id}' not found.", is_error=True)
        try:
            saved = await write_workspace_file(
                db=db,
                settings=settings,
                room_id=room_id,
                filename=str(args.get("filename", "")),
                author_agent=str(args.get("author_agent", "pickle")),
                content=str(args.get("content", "")),
            )
        except WorkspaceSecurityError as exc:
            return _tool_result(str(exc), is_error=True)
        await broadcaster.publish(
            DebateEvent(
                event="workspace_updated",
                room_id=room_id,
                data=saved.model_dump(),
            )
        )
        return _tool_result(saved.model_dump())

    return _tool_result(f"Unknown tool: {tool_name}", is_error=True)
