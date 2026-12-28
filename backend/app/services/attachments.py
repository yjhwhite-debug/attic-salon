from __future__ import annotations

import base64
import io
import mimetypes
import re
from pathlib import Path

from PIL import Image
from pypdf import PdfReader

from app.config import Settings
from app.db import Database, new_id
from app.models import AttachmentRecord

ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
ALLOWED_DOC_EXTS = {
    ".txt",
    ".md",
    ".csv",
    ".json",
    ".yaml",
    ".yml",
    ".py",
    ".js",
    ".ts",
    ".html",
    ".css",
    ".pdf",
}
MAX_EXTRACTED_CHARS = 16000


class AttachmentValidationError(ValueError):
    """Raised when an uploaded attachment violates size or type constraints."""


def _sanitize_original_name(name: str) -> str:
    base = Path(name or "upload").name
    cleaned = re.sub(r"[^A-Za-z0-9가-힣._ -]+", "_", base).strip(" .")
    return cleaned[:100] or "upload"


def _extract_pdf_text(raw: bytes) -> str:
    reader = PdfReader(io.BytesIO(raw))
    chunks: list[str] = []
    total = 0
    for page in reader.pages:
        text = (page.extract_text() or "").strip()
        if text:
            chunks.append(text)
            total += len(text)
            if total >= MAX_EXTRACTED_CHARS:
                break
    return "\n\n".join(chunks)[:MAX_EXTRACTED_CHARS]


def _process_image(raw: bytes, ext: str, max_dim: int) -> tuple[bytes, str]:
    with Image.open(io.BytesIO(raw)) as img:
        img.load()
        if max(img.size) > max_dim:
            img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)

        out = io.BytesIO()
        if ext in (".jpg", ".jpeg"):
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            img.save(out, format="JPEG", quality=85, optimize=True)
            return out.getvalue(), "image/jpeg"
        if ext == ".webp":
            img.save(out, format="WEBP", quality=85)
            return out.getvalue(), "image/webp"
        # default PNG
        img.save(out, format="PNG", optimize=True)
        return out.getvalue(), "image/png"


def row_to_attachment_record(row: dict) -> AttachmentRecord:
    mime = str(row["mime_type"])
    extracted = row.get("extracted_text")
    preview = (extracted[:240] + "...") if extracted and len(extracted) > 240 else extracted
    return AttachmentRecord(
        id=row["id"],
        room_id=row["room_id"],
        filename=row["filename"],
        mime_type=mime,
        size_bytes=int(row["size_bytes"]),
        is_image=mime.startswith("image/"),
        extracted_preview=preview,
        created_at=row["created_at"],
    )


async def save_room_attachment(
    *,
    db: Database,
    settings: Settings,
    room_id: str,
    original_filename: str,
    raw_bytes: bytes,
) -> AttachmentRecord:
    safe_name = _sanitize_original_name(original_filename)
    ext = Path(safe_name).suffix.lower()

    if ext not in ALLOWED_IMAGE_EXTS and ext not in ALLOWED_DOC_EXTS:
        raise AttachmentValidationError(
            f"지원하지 않는 파일 형식입니다 ({ext or '확장자 없음'}). "
            f"이미지(PNG/JPG/WEBP) 또는 문서(TXT/MD/CSV/JSON/PDF/코드)만 첨부할 수 있습니다."
        )

    is_image = ext in ALLOWED_IMAGE_EXTS
    max_bytes = settings.max_image_bytes if is_image else settings.max_doc_bytes
    if len(raw_bytes) > max_bytes:
        limit_mb = max_bytes / (1024 * 1024)
        raise AttachmentValidationError(
            f"파일 크기가 제한({limit_mb:.0f}MB)을 초과했습니다."
        )
    if not raw_bytes:
        raise AttachmentValidationError("빈 파일은 업로드할 수 없습니다.")

    extracted_text: str | None = None
    data_to_store = raw_bytes
    if is_image:
        try:
            data_to_store, mime_type = _process_image(
                raw_bytes, ext, settings.max_image_dimension
            )
        except Exception as exc:
            raise AttachmentValidationError(f"이미지 처리에 실패했습니다: {exc}") from exc
    else:
        mime_type = mimetypes.guess_type(safe_name)[0] or "text/plain"
        if ext == ".pdf":
            try:
                extracted_text = _extract_pdf_text(raw_bytes)
            except Exception as exc:
                raise AttachmentValidationError(
                    f"PDF 텍스트 추출에 실패했습니다: {exc}"
                ) from exc
        else:
            extracted_text = raw_bytes.decode("utf-8", errors="replace")[:MAX_EXTRACTED_CHARS]

    att_id = new_id()
    room_dir = (settings.uploads_dir / room_id).resolve()
    room_dir.mkdir(parents=True, exist_ok=True)
    target_path = (room_dir / f"{att_id}{ext}").resolve()
    if room_dir not in target_path.parents:
        raise AttachmentValidationError("잘못된 저장 경로입니다.")

    target_path.write_bytes(data_to_store)
    row = await db.add_attachment(
        att_id=att_id,
        room_id=room_id,
        filename=safe_name,
        mime_type=mime_type,
        size_bytes=len(data_to_store),
        storage_path=str(target_path),
        extracted_text=extracted_text,
    )
    return row_to_attachment_record(row)


async def load_multimodal_images(
    db: Database, room_id: str, max_images: int = 4
) -> list[dict[str, str]]:
    """Return lightweight base64 image dicts for multimodal LLM adapters."""
    rows = await db.list_attachments(room_id)
    images: list[dict[str, str]] = []
    for row in rows:
        if not str(row["mime_type"]).startswith("image/"):
            continue
        path = Path(row["storage_path"])
        if not path.is_file():
            continue
        b64 = base64.b64encode(path.read_bytes()).decode("ascii")
        images.append(
            {
                "filename": row["filename"],
                "mime_type": row["mime_type"],
                "b64_data": b64,
            }
        )
        if len(images) >= max_images:
            break
    return images
