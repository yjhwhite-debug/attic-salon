from __future__ import annotations

import os
import re
from pathlib import Path

from app.config import Settings
from app.db import Database
from app.models import WorkspaceFileRecord

ALLOWED_WORKSPACE_EXTS = {
    ".md",
    ".txt",
    ".json",
    ".csv",
    ".yaml",
    ".yml",
    ".html",
    ".css",
    ".py",
    ".js",
    ".ts",
}

_FILENAME_RE = re.compile(r"^[A-Za-z0-9가-힣._-]{1,100}$")
_WORKSPACE_BLOCK_RE = re.compile(
    r"```workspace:([^\s`\r\n]+)\r?\n(.*?)```",
    re.DOTALL,
)


class WorkspaceSecurityError(ValueError):
    """Raised when a workspace filename or payload violates security policy."""


def validate_workspace_filename(filename: str) -> str:
    clean = (filename or "").strip()
    if not clean:
        raise WorkspaceSecurityError("파일 이름이 비어 있습니다.")
    if "/" in clean or "\\" in clean or "\x00" in clean or ".." in clean:
        raise WorkspaceSecurityError(
            "경로 구분자나 상위 디렉터리 참조('..')는 허용되지 않습니다."
        )
    if clean.startswith(".") or clean.endswith("."):
        raise WorkspaceSecurityError("숨김 파일이나 잘못된 파일 이름은 허용되지 않습니다.")
    if not _FILENAME_RE.match(clean):
        raise WorkspaceSecurityError(
            "파일 이름은 영문, 숫자, 한글, '.', '_', '-'만 사용할 수 있습니다."
        )
    ext = Path(clean).suffix.lower()
    if ext not in ALLOWED_WORKSPACE_EXTS:
        allowed = ", ".join(sorted(ALLOWED_WORKSPACE_EXTS))
        raise WorkspaceSecurityError(
            f"허용되지 않은 확장자입니다 ({ext or '없음'}). 허용 목록: {allowed}"
        )
    return clean


def resolve_safe_workspace_path(
    settings: Settings, room_id: str, filename: str
) -> Path:
    if not re.match(r"^[A-Za-z0-9_-]{1,64}$", room_id):
        raise WorkspaceSecurityError("잘못된 토론방 ID입니다.")
    safe_name = validate_workspace_filename(filename)
    base_dir = (settings.workspaces_dir / room_id).resolve()
    target = (base_dir / safe_name).resolve()
    if base_dir not in target.parents:
        raise WorkspaceSecurityError("작업공간 외부 경로 접근이 차단되었습니다.")
    return target


async def write_workspace_file(
    *,
    db: Database,
    settings: Settings,
    room_id: str,
    filename: str,
    author_agent: str,
    content: str,
) -> WorkspaceFileRecord:
    safe_name = validate_workspace_filename(filename)
    encoded = content.encode("utf-8")
    if len(encoded) > settings.max_workspace_file_bytes:
        limit_kb = settings.max_workspace_file_bytes // 1024
        raise WorkspaceSecurityError(
            f"작업공간 파일 크기 제한({limit_kb}KB)을 초과했습니다."
        )

    target = resolve_safe_workspace_path(settings, room_id, safe_name)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(encoded)
    # Enforce non-executable file mode (rw-r--r--) on NAS storage
    try:
        os.chmod(target, 0o644)
    except OSError:
        pass

    row = await db.save_workspace_file(
        room_id=room_id,
        filename=safe_name,
        author_agent=author_agent.strip() or "user",
        content=content,
    )
    return WorkspaceFileRecord(**row)


def extract_workspace_blocks(markdown_text: str) -> list[tuple[str, str]]:
    """Extract optional ```workspace:<filename> ... ``` blocks from agent replies."""
    results: list[tuple[str, str]] = []
    for match in _WORKSPACE_BLOCK_RE.finditer(markdown_text or ""):
        fname = match.group(1).strip()
        body = match.group(2).rstrip("\r\n")
        if fname and body:
            results.append((fname, body))
    return results
