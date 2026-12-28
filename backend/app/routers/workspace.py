from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from app.models import DebateEvent, WorkspaceFileRecord, WorkspaceFileWriteRequest
from app.services.workspace import (
    WorkspaceSecurityError,
    validate_workspace_filename,
    write_workspace_file,
)

router = APIRouter(prefix="/api/rooms/{room_id}/workspace", tags=["workspace"])


@router.get("", response_model=list[WorkspaceFileRecord])
async def list_workspace_files(
    room_id: str, request: Request
) -> list[WorkspaceFileRecord]:
    db = request.app.state.db
    if await db.get_room(room_id) is None:
        raise HTTPException(status_code=404, detail="Room not found.")
    rows = await db.list_workspace_latest(room_id)
    return [WorkspaceFileRecord(**r) for r in rows]


@router.put("", response_model=WorkspaceFileRecord)
async def upsert_workspace_file(
    room_id: str, payload: WorkspaceFileWriteRequest, request: Request
) -> WorkspaceFileRecord:
    db = request.app.state.db
    settings = request.app.state.settings
    broadcaster = request.app.state.broadcaster
    if await db.get_room(room_id) is None:
        raise HTTPException(status_code=404, detail="Room not found.")

    try:
        saved = await write_workspace_file(
            db=db,
            settings=settings,
            room_id=room_id,
            filename=payload.filename,
            author_agent=payload.author_agent,
            content=payload.content,
        )
    except WorkspaceSecurityError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    await broadcaster.publish(
        DebateEvent(
            event="workspace_updated",
            room_id=room_id,
            data=saved.model_dump(),
        )
    )
    return saved


@router.get("/file", response_model=WorkspaceFileRecord)
async def read_workspace_file(
    room_id: str,
    request: Request,
    filename: str = Query(...),
    version: int | None = Query(default=None, ge=1),
) -> WorkspaceFileRecord:
    db = request.app.state.db
    if await db.get_room(room_id) is None:
        raise HTTPException(status_code=404, detail="Room not found.")
    try:
        safe_name = validate_workspace_filename(filename)
    except WorkspaceSecurityError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    row = await db.get_workspace_file(room_id, safe_name, version=version)
    if row is None:
        raise HTTPException(status_code=404, detail="Workspace file not found.")
    return WorkspaceFileRecord(**row)


@router.get("/versions", response_model=list[WorkspaceFileRecord])
async def list_workspace_file_versions(
    room_id: str,
    request: Request,
    filename: str = Query(...),
) -> list[WorkspaceFileRecord]:
    db = request.app.state.db
    if await db.get_room(room_id) is None:
        raise HTTPException(status_code=404, detail="Room not found.")
    try:
        safe_name = validate_workspace_filename(filename)
    except WorkspaceSecurityError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    rows = await db.list_workspace_versions(room_id, safe_name)
    return [WorkspaceFileRecord(**r) for r in rows]
