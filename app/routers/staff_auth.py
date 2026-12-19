# app/routers/staff_auth.py
"""Staff login, session and 2FA endpoints, plus the dependencies every other staff route uses."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from app.core.security import limiter
from app.deps import client_ip, rate_limit_ip
from app.services import staff as svc
from app.services.staff import StaffError

router = APIRouter(prefix="/api/v1/staff/auth", tags=["staff"])


def _raise(e: StaffError):
    raise HTTPException(e.http, e.code) from None


def current_staff(authorization: str = Header(default="")) -> dict:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "not_authenticated")
    try:
        staff = svc.authenticate_token(token.strip())
    except StaffError as e:
        _raise(e)
    ok, retry = limiter.hit(f"staff:{staff['id']}", 240, 60)
    if not ok:
        raise HTTPException(429, "too_many_requests", headers={"Retry-After": str(retry)})
    return staff


def require(permission: str):
    """Route dependency: the caller must be signed in AND their role must hold `permission`."""
    def _dep(staff: dict = Depends(current_staff)) -> dict:
        if not svc.has_permission(staff["role"], permission):
            raise HTTPException(403, "forbidden")
        return staff
    return _dep


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=200)
    code: str | None = Field(default=None, max_length=10)


class PasswordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    old_password: str = Field(max_length=200)
    new_password: str = Field(min_length=svc.MIN_PASSWORD, max_length=200)


class CodeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=6, max_length=10)


class DisableIn(CodeIn):
    password: str = Field(max_length=200)


@router.post("/login", dependencies=[Depends(rate_limit_ip("staff_login", 10, 600))])
async def login(body: LoginIn, request: Request):
    try:
        return await run_in_threadpool(svc.login, body.email, body.password, body.code, client_ip(request))
    except StaffError as e:
        _raise(e)


class TelegramIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    init_data: str = Field(min_length=10, max_length=4096)


@router.post("/telegram", dependencies=[Depends(rate_limit_ip("staff_tg_login", 20, 600))])
async def login_telegram(body: TelegramIn, request: Request):
    """Sign in from the Admin bot's Mini App (initData is signed with ADMIN_BOT_TOKEN)."""
    from app.config import settings
    from app.core.telegram_auth import InitDataError, validate_init_data
    from app.services import staff_events

    if not settings.admin_bot_token:
        raise HTTPException(503, "admin_bot_not_configured")
    try:
        tg = validate_init_data(body.init_data, settings.admin_bot_token, settings.initdata_max_age_seconds)
    except InitDataError:
        raise HTTPException(401, "invalid_init_data") from None
    try:
        return await run_in_threadpool(svc.login_telegram, tg.id, staff_events.owner_ids(), client_ip(request))
    except StaffError as e:
        _raise(e)


@router.post("/logout")
async def logout(staff: dict = Depends(current_staff)):
    await run_in_threadpool(svc.logout, staff["session_id"])
    return {"ok": True}


@router.get("/me")
def me(staff: dict = Depends(current_staff)):
    perms = svc.PERMISSIONS[staff["role"]]
    return {"staff": staff, "permissions": ["*"] if "*" in perms else sorted(perms)}


@router.post("/password")
async def change_password(body: PasswordIn, request: Request, staff: dict = Depends(current_staff)):
    try:
        await run_in_threadpool(svc.audit, staff, "staff.password_change", "staff", staff["id"], {}, client_ip(request))
        await run_in_threadpool(svc.change_password, staff["id"], body.old_password, body.new_password)
    except StaffError as e:
        _raise(e)
    return {"ok": True, "signed_out": True}


@router.post("/2fa/setup")
async def setup_2fa(staff: dict = Depends(current_staff)):
    try:
        return await run_in_threadpool(svc.setup_2fa, staff["id"])
    except StaffError as e:
        _raise(e)


@router.post("/2fa/enable")
async def enable_2fa(body: CodeIn, request: Request, staff: dict = Depends(current_staff)):
    try:
        await run_in_threadpool(svc.audit, staff, "staff.2fa_enable", "staff", staff["id"], {}, client_ip(request))
        await run_in_threadpool(svc.enable_2fa, staff["id"], body.code)
    except StaffError as e:
        _raise(e)
    return {"ok": True}


@router.post("/2fa/disable")
async def disable_2fa(body: DisableIn, request: Request, staff: dict = Depends(current_staff)):
    try:
        await run_in_threadpool(svc.audit, staff, "staff.2fa_disable", "staff", staff["id"], {}, client_ip(request))
        await run_in_threadpool(svc.disable_2fa, staff["id"], body.password, body.code)
    except StaffError as e:
        _raise(e)
    return {"ok": True}
