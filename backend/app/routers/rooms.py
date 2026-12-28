from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from app.models import (
    BridgeReplyRequest,
    DebatePhase,
    FollowUpRequest,
    InterjectRequest,
    RoomCreate,
    RoomDetail,
    RoomSummary,
)
from app.orchestrator.guardrails import clamp_rounds

router = APIRouter(prefix="/api/rooms", tags=["rooms"])


def _derive_title(topic: str, explicit: str | None) -> str:
    if explicit and explicit.strip():
        return explicit.strip()[:120]
    first_line = topic.strip().splitlines()[0].strip()
    return (first_line[:48] + "...") if len(first_line) > 48 else first_line


@router.get("", response_model=list[RoomSummary])
async def list_rooms(
    request: Request,
    q: str | None = Query(default=None, description="FTS5 search query"),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[RoomSummary]:
    db = request.app.state.db
    return await db.list_rooms(query_text=q, limit=limit)


@router.post("", response_model=RoomDetail, status_code=201)
async def create_room(payload: RoomCreate, request: Request) -> RoomDetail:
    db = request.app.state.db
    settings = request.app.state.settings
    orchestrator = request.app.state.orchestrator
    bridge = request.app.state.bridge

    max_rounds = clamp_rounds(payload.max_rounds, settings)
    token_budget = (
        payload.token_budget
        if payload.token_budget is not None
        else settings.default_session_token_budget
    )
    synthesizer = payload.synthesizer_agent or settings.default_synthesizer_agent

    room = await db.create_room(
        title=_derive_title(payload.topic, payload.title),
        topic=payload.topic.strip(),
        max_rounds=max_rounds,
        token_budget=token_budget,
        synthesizer_agent=synthesizer,
    )
    msg = await db.add_message(
        room_id=room.id,
        round_no=0,
        phase=DebatePhase.USER_QUERY,
        sender_type="user",
        content=payload.topic.strip(),
    )

    if payload.auto_start:
        await orchestrator.start_debate(room.id)

    refreshed = await db.get_room(room.id) or room
    return RoomDetail(
        **refreshed.model_dump(),
        messages=[msg],
        pending_bridge=bridge.get_pending(room.id),
    )


@router.get("/{room_id}", response_model=RoomDetail)
async def get_room(room_id: str, request: Request) -> RoomDetail:
    db = request.app.state.db
    bridge = request.app.state.bridge
    room = await db.get_room(room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found.")
    messages = await db.list_messages(room_id)
    return RoomDetail(
        **room.model_dump(),
        messages=messages,
        pending_bridge=bridge.get_pending(room_id),
    )


@router.delete("/{room_id}", status_code=204)
async def delete_room(room_id: str, request: Request) -> None:
    db = request.app.state.db
    orchestrator = request.app.state.orchestrator
    await orchestrator.stop(room_id)
    deleted = await db.delete_room(room_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Room not found.")


@router.post("/{room_id}/start")
async def start_room(room_id: str, request: Request) -> dict:
    orchestrator = request.app.state.orchestrator
    ok = await orchestrator.start_debate(room_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Room not found.")
    return {"ok": True, "room_id": room_id}


@router.post("/{room_id}/pause")
async def pause_room(room_id: str, request: Request) -> dict:
    orchestrator = request.app.state.orchestrator
    ok = await orchestrator.pause(room_id)
    if not ok:
        raise HTTPException(status_code=409, detail="Room is not currently running.")
    return {"ok": True, "room_id": room_id}


@router.post("/{room_id}/resume")
async def resume_room(room_id: str, request: Request) -> dict:
    orchestrator = request.app.state.orchestrator
    ok = await orchestrator.resume(room_id)
    if not ok:
        raise HTTPException(status_code=409, detail="Room is not paused.")
    return {"ok": True, "room_id": room_id}


@router.post("/{room_id}/interject")
async def interject_room(
    room_id: str, payload: InterjectRequest, request: Request
) -> dict:
    orchestrator = request.app.state.orchestrator
    ok = await orchestrator.interject(
        room_id, payload.content, resume_if_paused=payload.resume_if_paused
    )
    if not ok:
        raise HTTPException(status_code=404, detail="Room not found.")
    return {"ok": True, "room_id": room_id}


@router.post("/{room_id}/synthesize")
async def synthesize_room(room_id: str, request: Request) -> dict:
    orchestrator = request.app.state.orchestrator
    ok = await orchestrator.synthesize_now(room_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Room not found.")
    return {"ok": True, "room_id": room_id}


@router.post("/{room_id}/stop")
async def stop_room(room_id: str, request: Request) -> dict:
    db = request.app.state.db
    orchestrator = request.app.state.orchestrator
    room = await db.get_room(room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found.")
    await orchestrator.stop(room_id)
    return {"ok": True, "room_id": room_id}


@router.post("/{room_id}/followup")
async def followup_room(
    room_id: str, payload: FollowUpRequest, request: Request
) -> dict:
    db = request.app.state.db
    settings = request.app.state.settings
    orchestrator = request.app.state.orchestrator

    room = await db.get_room(room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found.")
    if orchestrator.is_running(room_id):
        raise HTTPException(
            status_code=409,
            detail="Debate is still running. Use /interject to steer an active debate.",
        )

    extra_rounds = clamp_rounds(payload.max_rounds or 1, settings)
    new_max = min(room.current_round + extra_rounds, room.current_round + settings.hard_max_rounds)
    await db.update_room_state(room_id, max_rounds=new_max)
    await db.add_message(
        room_id=room_id,
        round_no=room.current_round,
        phase=DebatePhase.USER_QUERY,
        sender_type="user",
        content=payload.content.strip(),
    )
    await orchestrator.start_debate(room_id)
    return {"ok": True, "room_id": room_id, "new_max_rounds": new_max}


@router.post("/{room_id}/bridge/reply")
async def submit_bridge_reply(
    room_id: str, payload: BridgeReplyRequest, request: Request
) -> dict:
    orchestrator = request.app.state.orchestrator
    ok = await orchestrator.submit_bridge_reply(
        room_id, payload.agent_id, payload.content
    )
    if not ok:
        raise HTTPException(
            status_code=409,
            detail=f"No pending bridge turn for agent '{payload.agent_id}' in room '{room_id}'.",
        )
    return {"ok": True, "room_id": room_id, "agent_id": payload.agent_id}


@router.post("/{room_id}/bridge/skip")
async def skip_bridge_turn(
    room_id: str,
    request: Request,
    agent_id: str | None = Query(default=None),
) -> dict:
    orchestrator = request.app.state.orchestrator
    ok = await orchestrator.skip_bridge(room_id, agent_id)
    if not ok:
        raise HTTPException(
            status_code=409, detail=f"No pending bridge turn in room '{room_id}'."
        )
    return {"ok": True, "room_id": room_id}
