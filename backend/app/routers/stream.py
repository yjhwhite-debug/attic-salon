from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

router = APIRouter(prefix="/api/rooms", tags=["stream"])


def _format_sse(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.get("/{room_id}/stream")
async def stream_room_events(room_id: str, request: Request) -> StreamingResponse:
    db = request.app.state.db
    broadcaster = request.app.state.broadcaster
    bridge = request.app.state.bridge

    room = await db.get_room(room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found.")

    async def event_generator() -> AsyncIterator[str]:
        # Send initial snapshot so reconnecting clients immediately sync state.
        yield _format_sse(
            "room_status",
            {
                "status": room.status.value,
                "current_round": room.current_round,
                "max_rounds": room.max_rounds,
                "used_tokens": room.used_tokens,
                "token_budget": room.token_budget,
            },
        )
        pending = bridge.get_pending(room_id)
        if pending is not None:
            yield _format_sse("bridge_waiting", pending.model_dump())

        async with broadcaster.subscribe(room_id) as queue:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    evt = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield _format_sse(evt.event, evt.data)
                except asyncio.TimeoutError:
                    # Keepalive comment prevents proxy/tunnel idle disconnects.
                    yield ": keepalive\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
