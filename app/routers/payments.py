# app/routers/payments.py
"""Player side of deposits and withdrawals. Staff review happens in staff_payments.py."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from app.config import settings
from app.deps import rate_limit_user
from app.services import payments
from app.services.payments import PaymentError

router = APIRouter(prefix="/api/v1/payments", tags=["payments"])


async def _run(fn, *args):
    try:
        return await run_in_threadpool(fn, *args)
    except PaymentError as e:
        raise HTTPException(e.http, e.code) from None


@router.get("/config")
async def config(user: dict = Depends(rate_limit_user("pay_config", 30, 60))):
    return await run_in_threadpool(payments.public_config)


@router.post("/deposits", status_code=201)
async def deposit(
    method: str = Form(..., max_length=20),
    amount: str = Form(..., max_length=14),
    txn_id: str = Form(..., max_length=80),
    sender: str | None = Form(None, max_length=40),
    image: UploadFile | None = File(None),
    user: dict = Depends(rate_limit_user("pay_deposit", 5, 600)),
):
    raw = await image.read(settings.upload_max_bytes + 1) if image is not None else None
    return await _run(payments.create_deposit, user["uid"], method, amount, txn_id, sender, raw or None)


@router.get("/deposits")
async def my_deposits(user: dict = Depends(rate_limit_user("pay_deposits", 30, 60))):
    return {"items": await run_in_threadpool(payments.my_deposits, user["uid"])}


class WithdrawIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    method: str = Field(max_length=20)
    amount_usd: str = Field(min_length=1, max_length=12)
    account: str = Field(min_length=5, max_length=60)


@router.post("/withdrawals", status_code=201)
async def withdraw(body: WithdrawIn, user: dict = Depends(rate_limit_user("pay_withdraw", 5, 600))):
    return await _run(payments.create_withdrawal, user["uid"], body.method, body.amount_usd, body.account)


@router.get("/withdrawals")
async def my_withdrawals(user: dict = Depends(rate_limit_user("pay_withdrawals", 30, 60))):
    return {"items": await run_in_threadpool(payments.my_withdrawals, user["uid"])}
