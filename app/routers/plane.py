# app/routers/plane.py
"""Plane Game API: public state + WebSocket stream, authenticated bet / cash-out."""
from __future__ import annotations

import asyncio
import re
import time
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field

from app.config import settings
from app.deps import rate_limit_ip, rate_limit_user
from app.services.plane import MAX_STAKE, MIN_STAKE, PlaneError, engine

router = APIRouter(prefix="/api/v1/plane", tags=["plane"])
MAX_WS_CLIENTS = 300
_ROUND = re.compile(r"^R[0-9]{10,16}$")


class BetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stake: int = Field(ge=MIN_STAKE, le=MAX_STAKE, strict=True)
    auto_cashout: float | None = Field(default=None, ge=1.01, le=1000)


def _raise(e: PlaneError):
    raise HTTPException(e.http, e.code) from None


@router.get("/state", dependencies=[Depends(rate_limit_ip("plane_state", 60, 60))])
def state():
    engine.last_activity = time.time()
    return engine.snapshot()


@router.post("/bet")
async def bet(body: BetIn, user: dict = Depends(rate_limit_user("plane_bet", 20, 60))):
    auto = Decimal(str(round(body.auto_cashout, 2))) if body.auto_cashout else None
    try:
        return await engine.place_bet(user["uid"], body.stake, auto)
    except PlaneError as e:
        _raise(e)


@router.post("/cashout")
async def cashout(user: dict = Depends(rate_limit_user("plane_cashout", 60, 60))):
    try:
        return await engine.cashout(user["uid"])
    except PlaneError as e:
        _raise(e)


@router.get("/mine")
def mine(user: dict = Depends(rate_limit_user("plane_mine", 120, 60))):
    return {"current": engine.mine(user["uid"])}


@router.get("/my-bets")
def my_bets(limit: int = Query(30, ge=1, le=50),
            user: dict = Depends(rate_limit_user("plane_history", 20, 60))):
    return {"items": engine.my_bets(user["uid"], limit)}


@router.get("/verify/{round_code}", dependencies=[Depends(rate_limit_ip("plane_verify", 30, 60))])
def verify(round_code: str):
    if not _ROUND.match(round_code):
        raise HTTPException(404, "round_not_found")
    result = engine.verify(round_code)
    if result is None:
        raise HTTPException(404, "round_not_found")
    return result


@router.websocket("/ws")
async def stream(websocket: WebSocket):
    """Public, read-only round feed. Carries no account data, so no login is needed."""
    origin = websocket.headers.get("origin")
    if origin and settings.webapp_url and origin.rstrip("/") != settings.webapp_url:
        await websocket.close(code=1008)
        return
    if engine.client_count() >= MAX_WS_CLIENTS:
        await websocket.close(code=1013)
        return
    await websocket.accept()
    q = engine.subscribe()
    try:
        await websocket.send_json({"type": "snapshot", **engine.snapshot()})
        while True:
            try:
                event = await asyncio.wait_for(q.get(), timeout=25)
            except asyncio.TimeoutError:
                event = {"type": "ping", "server_time_ms": int(time.time() * 1000)}
            await websocket.send_json(event)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        engine.unsubscribe(q)
