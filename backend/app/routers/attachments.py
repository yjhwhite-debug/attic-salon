from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from app.models import AttachmentRecord
from app.services.attachments import (
    AttachmentValidationError,
    row_to_attachment_record,
    save_room_attachment,
)

router = APIRouter(prefix="/api/rooms/{room_id}/attachments", tags=["attachments"])


@router.get("", response_model=list[AttachmentRecord])
async def list_attachments(room_id: str, request: Request) -> list[AttachmentRecord]:
    db = request.app.state.db
    room = await db.get_room(room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found.")
    rows = await db.list_attachments(room_id)
    return [row_to_attachment_record(r) for r in rows]


@router.post("", response_model=AttachmentRecord, status_code=201)
async def upload_attachment(
    room_id: str,
    request: Request,
    file: UploadFile = File(...),
) -> AttachmentRecord:
    db = request.app.state.db
    settings = request.app.state.settings
    room = await db.get_room(room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found.")

    raw = await file.read()
    try:
        return await save_room_attachment(
            db=db,
            settings=settings,
            room_id=room_id,
            original_filename=file.filename or "upload",
            raw_bytes=raw,
        )
    except AttachmentValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{att_id}/file")
async def download_attachment_file(
    room_id: str, att_id: str, request: Request
) -> FileResponse:
    db = request.app.state.db
    row = await db.get_attachment(room_id, att_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Attachment not found.")
    path = Path(row["storage_path"])
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Attachment file missing on disk.")
    return FileResponse(
        path,
        media_type=row["mime_type"],
        filename=row["filename"],
    )


@router.delete("/{att_id}", status_code=204)
async def delete_attachment(room_id: str, att_id: str, request: Request) -> None:
    db = request.app.state.db
    deleted = await db.delete_attachment(room_id, att_id)
    if deleted is None:
        raise HTTPException(status_code=404, detail="Attachment not found.")
    path = Path(deleted["storage_path"])
    try:
        if path.is_file():
            path.unlink()
    except OSError:
        pass
