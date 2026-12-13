# app/routers/staff_support.py
"""Support inbox for the private team dashboard. Every ticket created by a player appears here."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from app.deps import client_ip
from app.routers.staff_auth import require
from app.services import staff as staffsvc
from app.services import support
from app.services.support import SupportError

router = APIRouter(prefix="/api/v1/staff/tickets", tags=["staff-support"])
_CODE = re.compile(r"^GA-T-[0-9]{6}$")


class ReplyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str = Field(min_length=1, max_length=4000)
    internal: bool = False                       # true = private team note, never shown to the player
    status: str | None = Field(default=None, pattern="^(open|in_progress|waiting_user|resolved)$")


class StatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = Field(pattern="^(open|in_progress|waiting_user|resolved)$")


class AssignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    staff_id: str | None = Field(default=None, max_length=40)


class PriorityIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    priority: str = Field(pattern="^(low|normal|high|urgent)$")


class CategoryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: str = Field(pattern="^(problem|technical|payment_info|game|tournament|other)$")


def _code(value: str) -> str:
    if not _CODE.match(value):
        raise HTTPException(404, "ticket_not_found")
    return value


async def _run(fn, *args):
    try:
        return await run_in_threadpool(fn, *args)
    except SupportError as e:
        raise HTTPException(e.http, e.code) from None


@router.get("")
async def inbox(
    status: str | None = Query(None, pattern="^(open|in_progress|waiting_user|resolved)$"),
    priority: str | None = Query(None, pattern="^(low|normal|high|urgent)$"),
    assigned_to: str | None = Query(None, max_length=40, description="staff id, or 'none' for unassigned"),
    limit: int = Query(100, ge=1, le=200),
    staff: dict = Depends(require("tickets.read")),
):
    return {"items": await _run(support.list_for_staff, status, priority, assigned_to, limit)}


@router.get("/assignees")
async def assignees(staff: dict = Depends(require("tickets.read"))):
    return {"items": await run_in_threadpool(staffsvc.assignees)}


@router.get("/{code}")
async def conversation(code: str, staff: dict = Depends(require("tickets.read"))):
    return await _run(support.get_for_staff, _code(code))


@router.post("/{code}/reply")
async def reply(code: str, body: ReplyIn, request: Request, staff: dict = Depends(require("tickets.reply"))):
    if body.status and not staffsvc.has_permission(staff["role"], "tickets.manage"):
        raise HTTPException(403, "forbidden")
    await run_in_threadpool(staffsvc.audit, staff, "ticket.reply", "ticket", _code(code),
                            {"internal": body.internal, "status": body.status}, client_ip(request))
    return await _run(support.staff_reply, code, staff["id"], body.body.strip(), body.internal, None, body.status)


@router.post("/{code}/status")
async def set_status(code: str, body: StatusIn, request: Request, staff: dict = Depends(require("tickets.manage"))):
    await run_in_threadpool(staffsvc.audit, staff, "ticket.status", "ticket", _code(code),
                            {"status": body.status}, client_ip(request))
    await _run(support.set_status, code, body.status, staff["id"])
    return {"ok": True}


@router.post("/{code}/assign")
async def assign(code: str, body: AssignIn, request: Request, staff: dict = Depends(require("tickets.manage"))):
    await run_in_threadpool(staffsvc.audit, staff, "ticket.assign", "ticket", _code(code),
                            {"assigned_to": body.staff_id}, client_ip(request))
    await _run(support.assign, code, body.staff_id)
    return {"ok": True}


@router.post("/{code}/priority")
async def priority(code: str, body: PriorityIn, request: Request, staff: dict = Depends(require("tickets.manage"))):
    await run_in_threadpool(staffsvc.audit, staff, "ticket.priority", "ticket", _code(code),
                            {"priority": body.priority}, client_ip(request))
    await _run(support.set_priority, code, body.priority)
    return {"ok": True}


@router.post("/{code}/category")
async def category(code: str, body: CategoryIn, request: Request, staff: dict = Depends(require("tickets.manage"))):
    await run_in_threadpool(staffsvc.audit, staff, "ticket.category", "ticket", _code(code),
                            {"category": body.category}, client_ip(request))
    await _run(support.set_category, code, body.category)
    return {"ok": True}
