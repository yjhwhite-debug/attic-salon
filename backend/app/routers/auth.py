from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.auth import SESSION_COOKIE_NAME, get_client_ip

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=256)


@router.get("/status")
async def auth_status(request: Request) -> dict[str, bool]:
    auth_mgr = request.app.state.auth_manager
    if not auth_mgr.enabled:
        return {"auth_enabled": False, "authenticated": True}
    cookie = request.cookies.get(SESSION_COOKIE_NAME)
    return {
        "auth_enabled": True,
        "authenticated": auth_mgr.verify_token(cookie),
    }


@router.post("/login")
async def login(payload: LoginRequest, request: Request, response: Response) -> dict:
    auth_mgr = request.app.state.auth_manager
    login_limiter = request.app.state.login_limiter

    if not login_limiter.allow(get_client_ip(request)):
        raise HTTPException(
            status_code=429,
            detail="로그인 시도가 너무 많습니다. 잠시 후 다시 시도해 주세요.",
        )

    if not auth_mgr.verify_password(payload.password):
        raise HTTPException(status_code=401, detail="비밀번호가 올바르지 않습니다.")

    token = auth_mgr.create_token()
    is_https = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").lower() == "https"
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=is_https,
        max_age=auth_mgr.ttl_sec,
        path="/",
    )
    return {"ok": True, "authenticated": True}


@router.post("/logout")
async def logout(response: Response) -> dict:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"ok": True, "authenticated": False}
