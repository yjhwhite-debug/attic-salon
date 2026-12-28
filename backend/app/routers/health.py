from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, Request

router = APIRouter(prefix="/api", tags=["health"])


def _read_rss_mb() -> float | None:
    """Read current process RSS in MB on Linux without external deps like psutil."""
    statm = Path("/proc/self/statm")
    if not statm.exists():
        return None
    try:
        fields = statm.read_text().split()
        rss_pages = int(fields[1])
        page_size = os.sysconf("SC_PAGE_SIZE")
        return round((rss_pages * page_size) / (1024 * 1024), 2)
    except (OSError, ValueError, IndexError):
        return None


@router.get("/health")
async def health_check(request: Request) -> dict:
    settings = request.app.state.settings
    return {
        "status": "ok",
        "app_name": settings.app_name,
        "env": settings.app_env,
        "memory_rss_mb": _read_rss_mb(),
    }
