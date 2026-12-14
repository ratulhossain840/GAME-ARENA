# app/routers/wallet.py
"""Read-only wallet API. Players can never change a balance directly; it changes only through
services/wallet.apply_tx() (tournaments, deposits, withdrawals, rewards, staff adjustments).
The balance is in integer USD cents."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core import money
from app.deps import rate_limit_user
from app.services import wallet

router = APIRouter(prefix="/api/v1/wallet", tags=["wallet"])


def _iso(value):
    return value.isoformat() if isinstance(value, datetime) else value


@router.get("")
def get_wallet(user: dict = Depends(rate_limit_user("wallet", 60, 60))):
    return {"balances": wallet.get_balances(user["uid"]), "bdt_per_usd": money.BDT_PER_USD}


@router.get("/history")
def get_history(
    limit: int = Query(30, ge=1, le=100),
    before: str | None = Query(None, max_length=40, description="ISO time from next_before"),
    user: dict = Depends(rate_limit_user("wallet_history", 30, 60)),
):
    cursor = None
    if before:
        try:
            cursor = datetime.fromisoformat(before)
        except ValueError:
            raise HTTPException(400, "bad_cursor") from None
    rows = wallet.list_history(user["uid"], limit=limit, before=cursor)
    items = [{**r, "created_at": _iso(r.get("created_at"))} for r in rows]
    next_before = items[-1]["created_at"] if len(items) == limit else None
    return {"items": items, "next_before": next_before}
