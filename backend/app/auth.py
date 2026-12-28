from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections import deque
from typing import Callable

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

SESSION_COOKIE_NAME = "attic_session"


def _pbkdf2_digest(password: str, salt: str) -> str:
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        120_000,
    )
    return dk.hex()


class SessionAuthManager:
    """Zero-dependency single-admin password auth with HMAC-SHA256 HttpOnly cookies."""

    def __init__(
        self,
        *,
        admin_password: str,
        signing_secret: str,
        ttl_hours: int = 168,
    ) -> None:
        self._enabled = bool(admin_password.strip())
        self._signing_secret = signing_secret.encode("utf-8")
        self._ttl_sec = ttl_hours * 3600
        self._salt = secrets.token_hex(16)
        self._password_hash = (
            _pbkdf2_digest(admin_password.strip(), self._salt) if self._enabled else ""
        )

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def ttl_sec(self) -> int:
        return self._ttl_sec

    def verify_password(self, candidate: str) -> bool:
        if not self._enabled:
            return True
        digest = _pbkdf2_digest(candidate.strip(), self._salt)
        return secrets.compare_digest(digest, self._password_hash)

    def create_token(self) -> str:
        exp = int(time.time()) + self._ttl_sec
        nonce = secrets.token_hex(12)
        payload = f"{exp}.{nonce}"
        sig = hmac.new(
            self._signing_secret, payload.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        return f"{payload}.{sig}"

    def verify_token(self, token: str | None) -> bool:
        if not self._enabled:
            return True
        if not token:
            return False
        parts = token.split(".")
        if len(parts) != 3:
            return False
        exp_str, nonce, sig = parts
        try:
            exp = int(exp_str)
        except ValueError:
            return False
        if exp < int(time.time()):
            return False
        payload = f"{exp_str}.{nonce}"
        expected = hmac.new(
            self._signing_secret, payload.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        return secrets.compare_digest(sig, expected)


class SlidingWindowRateLimiter:
    """Tiny in-memory sliding-window rate limiter (no Redis needed on NAS)."""

    def __init__(self, max_requests: int, window_sec: int, max_keys: int = 2048) -> None:
        self._max_requests = max_requests
        self._window_sec = window_sec
        self._max_keys = max_keys
        self._buckets: dict[str, deque[float]] = {}

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self._window_sec
        bucket = self._buckets.get(key)
        if bucket is None:
            if len(self._buckets) >= self._max_keys:
                self._buckets.clear()
            bucket = deque()
            self._buckets[key] = bucket
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self._max_requests:
            return False
        bucket.append(now)
        return True


def get_client_ip(request: Request) -> str:
    cf_ip = request.headers.get("cf-connecting-ip")
    if cf_ip:
        return cf_ip.strip()
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


_PUBLIC_API_PATHS = {
    "/api/health",
    "/api/auth/status",
    "/api/auth/login",
    "/api/auth/logout",
}


class SecurityMiddleware(BaseHTTPMiddleware):
    """Enforces session auth on admin API routes and rate limits on auth/bridge routes."""

    async def dispatch(self, request: Request, call_next: Callable):
        path = request.url.path
        client_ip = get_client_ip(request)

        # 1. Rate-limit external bridge & MCP endpoints
        if (
            path == "/mcp"
            or path.startswith("/agent/")
            or path.startswith("/api/v1/bridge/")
        ):
            bridge_limiter: SlidingWindowRateLimiter | None = getattr(
                request.app.state, "bridge_limiter", None
            )
            if bridge_limiter is not None and not bridge_limiter.allow(client_ip):
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Too many bridge requests. Please slow down."},
                )
            return await call_next(request)

        # 2. Enforce optional admin session cookie on /api/* (excluding public & bridge v1)
        if path.startswith("/api/") and path not in _PUBLIC_API_PATHS:
            auth_mgr: SessionAuthManager | None = getattr(
                request.app.state, "auth_manager", None
            )
            if auth_mgr is not None and auth_mgr.enabled:
                cookie_val = request.cookies.get(SESSION_COOKIE_NAME)
                if not auth_mgr.verify_token(cookie_val):
                    return JSONResponse(
                        status_code=401,
                        content={"detail": "Authentication required."},
                    )

        return await call_next(request)
