# app/routers/staff_players.py
"""Team dashboard: Free Fire player checker (GamesKinbo), participant checks, API status, moderation notes.

Permissions: players.lookup (operations, team, management), api.manage (management only),
users.manage for writing notes. The API key never appears in any response."""
from __future__ import annotations

import csv
import io
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from app import db
from app.routers.staff_auth import require
from app.services import gameskinbo as gk, staff as svc
from app.deps import client_ip

log = logging.getLogger("game_arena.staff_players")
router = APIRouter(prefix="/api/v1/staff/players", tags=["staff-players"])

MAX_JOB_CALLS = 200


async def _audit(staff, action, target_type=None, target_id=None, detail=None, request: Request | None = None):
    await run_in_threadpool(svc.audit, staff, action, target_type, target_id, detail or {},
                            client_ip(request) if request else None)


async def _run(fn, *args):
    try:
        return await run_in_threadpool(fn, *args)
    except gk.GameskinboError as e:
        headers = {"Retry-After": str(e.retry_after)} if e.retry_after else None
        raise HTTPException(e.http, detail=e.detail(), headers=headers) from None


@router.get("/lookup")
async def lookup(request: Request, uid: str = Query(..., max_length=40), region: str | None = Query(None, max_length=8),
                 refresh: bool = False, staff: dict = Depends(require("players.lookup"))):
    if refresh:                                   # a forced refresh spends provider quota: record who did it
        await _audit(staff, "players.lookup.refresh", "ff_uid", uid[:20], {"region": region}, request)
    return await _run(gk.lookup, uid, region, staff, refresh)


@router.get("/history")
async def history(limit: int = Query(50, ge=1, le=200), staff: dict = Depends(require("players.lookup"))):
    return {"items": await run_in_threadpool(gk.recent_searches, limit)}


@router.get("/api-status")
async def api_status(staff: dict = Depends(require("api.manage"))):
    return await run_in_threadpool(gk.api_status)


class SettingsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cache_hours: int = Field(ge=1, le=720)


@router.post("/settings")
async def settings_update(body: SettingsBody, request: Request, staff: dict = Depends(require("api.manage"))):
    await _audit(staff, "gameskinbo.settings", "system_settings", "gameskinbo", {"cache_hours": body.cache_hours}, request)
    await _run(gk.set_cache_hours, body.cache_hours, staff["id"])
    return {"ok": True, "cache_hours": body.cache_hours}


@router.get("/check-tournament/{tid}/plan")
async def plan(tid: str, staff: dict = Depends(require("players.lookup"))):
    return await run_in_threadpool(gk.plan_check, tid)


class JobBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_calls: int = Field(ge=1, le=MAX_JOB_CALLS)


@router.post("/check-tournament/{tid}/start")
async def start(tid: str, body: JobBody, request: Request, staff: dict = Depends(require("players.lookup"))):
    await _audit(staff, "players.bulk_check", "tournament", tid, {"max_calls": body.max_calls}, request)
    job_id = await run_in_threadpool(gk.start_check_job, tid, body.max_calls, staff)
    return {"job_id": job_id}


@router.get("/jobs/{job_id}")
async def job(job_id: str, staff: dict = Depends(require("players.lookup"))):
    j = gk.job_status(job_id)
    if j is None:
        raise HTTPException(404, "job_not_found")
    return j


@router.get("/check-tournament/{tid}/participants")
async def participants(tid: str, staff: dict = Depends(require("players.lookup"))):
    return {"items": await run_in_threadpool(gk.participants_with_checks, tid)}


@router.get("/check-tournament/{tid}/report.csv")
async def report(tid: str, request: Request, staff: dict = Depends(require("players.lookup"))):
    await _audit(staff, "players.export", "tournament", tid, {}, request)
    rows = await run_in_threadpool(gk.participants_with_checks, tid)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["room", "slot", "ff_uid", "typed_name", "api_nickname", "name_match", "level", "region", "likes",
                "br_max_rank", "cs_max_rank", "checked_at", "status"])
    for r in rows:
        c = r.get("check") or {}
        w.writerow([gk.csv_safe(x) for x in (
            r.get("room_no"), r.get("slot_no"), r.get("ff_uid"), r.get("ff_name"), c.get("nickname") or "Not Available",
            c.get("name_match") or "not checked", c.get("level") if c else "Not Available",
            c.get("region") or "Not Available", c.get("likes") if c else "Not Available",
            c.get("br_max_rank") or "Not Available", c.get("cs_max_rank") or "Not Available",
            c.get("checked_at") or "", r.get("status"))])
    data = "﻿" + buf.getvalue()                    # BOM so Excel shows Bangla names correctly
    return Response(data.encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="players-{tid}.csv"'})


# ───────────── moderation notes (private, never shown to players) ─────────────
class NoteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = Field(min_length=1, max_length=1000)


def _list_notes(uid: str) -> list[dict]:
    q = db.get_db().collection(db.USER_NOTES).where("ff_uid", "==", uid).limit(100)
    out = []
    for s in q.stream():
        d = s.to_dict()
        ts = d.get("created_at")
        out.append({"id": s.id, "note": d.get("note"), "staff_name": d.get("staff_name"),
                    "created_at": ts.isoformat() if hasattr(ts, "isoformat") else None})
    return sorted(out, key=lambda x: x["created_at"] or "", reverse=True)     # sorted here: no index needed


def _add_note(uid: str, note: str, staff: dict) -> None:
    from firebase_admin import firestore

    db.get_db().collection(db.USER_NOTES).add({
        "ff_uid": uid, "note": note.strip(), "staff_id": staff["id"], "staff_name": staff.get("display_name"),
        "created_at": firestore.SERVER_TIMESTAMP})


@router.get("/notes/{uid}")
async def notes(uid: str, staff: dict = Depends(require("players.lookup"))):
    return {"items": await run_in_threadpool(_list_notes, await _run(gk.normalize_uid, uid))}


@router.post("/notes/{uid}")
async def add_note(uid: str, body: NoteBody, request: Request, staff: dict = Depends(require("users.manage"))):
    uid = await _run(gk.normalize_uid, uid)
    await _audit(staff, "players.note", "ff_uid", uid, {"length": len(body.note)}, request)
    await run_in_threadpool(_add_note, uid, body.note, staff)
    return {"ok": True}
