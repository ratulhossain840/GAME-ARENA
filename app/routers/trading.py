# app/routers/trading.py
"""Trading Challenge (educational demo) API."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from app.deps import rate_limit_user
from app.services import trading
from app.services.trading import TradingError

router = APIRouter(prefix="/api/v1/trading", tags=["trading"])
_ID = re.compile(r"^[A-Za-z0-9]{20}$")


class OpenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    side: str = Field(pattern="^(buy|sell)$")
    stake: int = Field(ge=trading.MIN_STAKE, le=trading.MAX_STAKE, strict=True)


def _raise(e: TradingError):
    raise HTTPException(e.http, e.code) from None


@router.get("/info")
def info(_: dict = Depends(rate_limit_user("trade_info", 30, 60))):
    return {"min_stake": trading.MIN_STAKE, "max_stake": trading.MAX_STAKE,
            "session_seconds": trading.SESSION_SECONDS, "reward_pct": trading.REWARD_PCT,
            "disclosure": trading.DISCLOSURE, "demo": True}


@router.post("/trades", status_code=201)
async def open_trade(body: OpenIn, user: dict = Depends(rate_limit_user("trade_open", 10, 60))):
    try:
        return await run_in_threadpool(trading.open_trade, user["uid"], body.side, body.stake)
    except TradingError as e:
        _raise(e)


@router.get("/trades/open")
async def open_list(user: dict = Depends(rate_limit_user("trade_open_list", 60, 60))):
    return {"items": await run_in_threadpool(trading.open_trades, user["uid"])}


@router.get("/trades/{trade_id}")
async def one(trade_id: str, user: dict = Depends(rate_limit_user("trade_view", 120, 60))):
    if not _ID.match(trade_id):
        raise HTTPException(404, "trade_not_found")
    try:
        return await run_in_threadpool(trading.get_trade, user["uid"], trade_id)
    except TradingError as e:
        _raise(e)


@router.get("/trades")
async def history(limit: int = Query(30, ge=1, le=50),
                  user: dict = Depends(rate_limit_user("trade_history", 20, 60))):
    return {"items": await run_in_threadpool(trading.history, user["uid"], limit)}
