# app/routers/tournaments.py
"""Player-facing tournament API (Free Fire and Ludo King)."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from app.deps import rate_limit_user
from app.services import appconfig, tournaments
from app.services.tournaments import TournamentError

router = APIRouter(prefix="/api/v1/tournaments", tags=["tournaments"])
_TID = re.compile(r"^T[0-9]{5,8}$")


class JoinIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Free Fire needs the UID and in-game name; Ludo sends neither (the Telegram identity is used).
    ff_uid: str | None = Field(default=None, min_length=6, max_length=14, pattern=r"^[0-9০-৯]+$")
    ff_uid_confirm: str | None = Field(default=None, min_length=6, max_length=14, pattern=r"^[0-9০-৯]+$")
    ff_name: str | None = Field(default=None, min_length=2, max_length=30)
    accepted_rules: bool


def _tid(value: str) -> str:
    if not _TID.match(value):
        raise HTTPException(404, "tournament_not_found")
    return value


def _raise(e: TournamentError):
    raise HTTPException(e.http, e.code) from None


@router.get("")
async def list_tournaments(
    status: str = Query("upcoming", pattern="^(upcoming|live|completed)$"),
    game: str | None = Query(None, pattern="^(freefire|ludo)$"),
    user: dict = Depends(rate_limit_user("tour_list", 60, 60)),
):
    try:
        items = await run_in_threadpool(tournaments.list_public, status, 100, game)
        mine = await run_in_threadpool(tournaments.my_tournament_ids, user["uid"])
    except TournamentError as e:
        _raise(e)
    return {"items": [{**t, "joined": t["id"] in mine} for t in items]}


@router.get("/mine")
async def my_registrations(user: dict = Depends(rate_limit_user("tour_mine", 30, 60))):
    return {"items": await run_in_threadpool(tournaments.my_registrations, user["uid"])}


@router.get("/{tid}")
async def detail(tid: str, user: dict = Depends(rate_limit_user("tour_detail", 60, 60))):
    try:
        out = await run_in_threadpool(tournaments.get_public, _tid(tid))
        out["default_rules"] = await run_in_threadpool(appconfig.default_rules, out.get("game_id", "freefire"))
        return out
    except TournamentError as e:
        _raise(e)


@router.post("/{tid}/join", status_code=201)
async def join(tid: str, body: JoinIn, user: dict = Depends(rate_limit_user("tour_join", 6, 60))):
    if not body.accepted_rules:
        raise HTTPException(400, "rules_not_accepted")
    if body.ff_uid is not None and (tournaments.normalize_digits(body.ff_uid) !=
                                    tournaments.normalize_digits(body.ff_uid_confirm or "")):
        raise HTTPException(400, "ff_uid_confirmation_mismatch")
    try:
        return await run_in_threadpool(tournaments.join, user["uid"], _tid(tid), body.ff_uid, body.ff_name)
    except TournamentError as e:
        _raise(e)


@router.get("/{tid}/room")
async def room(tid: str, user: dict = Depends(rate_limit_user("tour_room", 30, 60))):
    try:
        return await run_in_threadpool(tournaments.room_for_user, user["uid"], _tid(tid))
    except TournamentError as e:
        _raise(e)
