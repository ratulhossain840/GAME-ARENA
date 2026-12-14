# app/routers/staff_payments.py
"""Management review of deposits and withdrawals, and payment settings.
Every action is written to the audit log BEFORE it runs. Only management ("*") holds these permissions."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from app.core import money
from app.deps import client_ip
from app.routers.staff_auth import require
from app.services import payments, staff as svc
from app.services.payments import PaymentError

router = APIRouter(prefix="/api/v1/staff/payments", tags=["staff-payments"])
_DEP = re.compile(r"^D[0-9]{6,9}$")
_WD = re.compile(r"^W[0-9]{6,9}$")


async def _audit(staff, action, target_type, target_id, detail, request: Request):
    await run_in_threadpool(svc.audit, staff, action, target_type, target_id, detail, client_ip(request))


async def _run(fn, *args):
    try:
        return await run_in_threadpool(fn, *args)
    except PaymentError as e:
        raise HTTPException(e.http, e.code) from None


def _id(rx, v, code):
    if not rx.match(v):
        raise HTTPException(404, code)
    return v


@router.get("/deposits")
async def deposits(status: str = Query("pending", pattern="^(pending|approved|rejected)$"),
                   staff: dict = Depends(require("payments.review"))):
    return {"items": await run_in_threadpool(payments.list_for_staff, "deposits", status)}


class ApproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    credit_usd: str | None = Field(default=None, max_length=12, description="Only to correct the amount")


@router.post("/deposits/{dep_id}/approve")
async def approve(dep_id: str, body: ApproveIn, request: Request, staff: dict = Depends(require("payments.review"))):
    _id(_DEP, dep_id, "deposit_not_found")
    credit = None
    if body.credit_usd is not None:
        try:
            credit = money.parse_usd(body.credit_usd)
        except money.MoneyError:
            raise HTTPException(400, "invalid_amount") from None
    await _audit(staff, "deposit.approve", "deposit", dep_id, {"credit_cents": credit}, request)
    return await _run(payments.approve_deposit, dep_id, staff["id"], credit)


class ReasonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=3, max_length=300)


@router.post("/deposits/{dep_id}/reject")
async def reject(dep_id: str, body: ReasonIn, request: Request, staff: dict = Depends(require("payments.review"))):
    _id(_DEP, dep_id, "deposit_not_found")
    await _audit(staff, "deposit.reject", "deposit", dep_id, {"reason": body.reason}, request)
    return await _run(payments.reject_deposit, dep_id, staff["id"], body.reason)


@router.get("/withdrawals")
async def withdrawals(status: str = Query("pending", pattern="^(pending|paid|rejected)$"),
                      staff: dict = Depends(require("payments.review"))):
    return {"items": await run_in_threadpool(payments.list_for_staff, "withdrawals", status)}


class PaidIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    payout_ref: str = Field(min_length=4, max_length=120, description="Transaction ID of the payout you sent")


@router.post("/withdrawals/{wd_id}/paid")
async def paid(wd_id: str, body: PaidIn, request: Request, staff: dict = Depends(require("payments.review"))):
    _id(_WD, wd_id, "withdrawal_not_found")
    await _audit(staff, "withdrawal.paid", "withdrawal", wd_id, {"payout_ref": body.payout_ref}, request)
    return await _run(payments.mark_withdrawal_paid, wd_id, staff["id"], body.payout_ref)


@router.post("/withdrawals/{wd_id}/reject")
async def reject_wd(wd_id: str, body: ReasonIn, request: Request, staff: dict = Depends(require("payments.review"))):
    _id(_WD, wd_id, "withdrawal_not_found")
    await _audit(staff, "withdrawal.reject", "withdrawal", wd_id, {"reason": body.reason}, request)
    return await _run(payments.reject_withdrawal, wd_id, staff["id"], body.reason)


# ───────────── settings: receiving accounts, limits, on/off ─────────────
@router.get("/config")
async def get_config(staff: dict = Depends(require("settings.manage"))):
    return {"methods": await run_in_threadpool(payments.get_config),
            "labels": {k: v["label"] for k, v in payments.METHODS.items()}}


class MethodConfigIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    deposit_enabled: bool | None = None
    withdraw_enabled: bool | None = None
    deposit_account: str | None = Field(default=None, max_length=120)
    min_deposit_usd: str | None = Field(default=None, max_length=12)
    max_deposit_usd: str | None = Field(default=None, max_length=12)
    min_withdraw_usd: str | None = Field(default=None, max_length=12)
    max_withdraw_usd: str | None = Field(default=None, max_length=12)
    note: str | None = Field(default=None, max_length=300)


@router.post("/config/{method}")
async def set_config(method: str, body: MethodConfigIn, request: Request, staff: dict = Depends(require("settings.manage"))):
    changes = {}
    try:
        for k, v in body.model_dump(exclude_none=True).items():
            if k.endswith("_usd"):
                changes[k[:-4] + "_cents"] = money.parse_usd(v)
            else:
                changes[k] = v
    except money.MoneyError:
        raise HTTPException(400, "invalid_amount") from None
    await _audit(staff, "payments.config", "payment_method", method, changes, request)
    return await _run(payments.set_config, method, changes, staff["id"])
