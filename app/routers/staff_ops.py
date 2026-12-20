# app/routers/staff_ops.py
"""Private team dashboard: overview, users and wallets, tournaments and rooms, proof review,
notifications, referrals, staff accounts and the audit log.

Every route names the permission it needs. Sensitive actions write the audit log FIRST: if the log
cannot be written the action is refused."""
from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from app import db
from app.core import money
from app.deps import client_ip, invalidate_user
from app.routers.staff_auth import require
from app.services import appconfig, notifications, proofs, staff as svc, staff_events, tournaments, wallet
from app.services.proofs import ProofError
from app.services.staff import StaffError
from app.services.tournaments import TournamentError

log = logging.getLogger("game_arena.staff_ops")
router = APIRouter(prefix="/api/v1/staff", tags=["staff-ops"])

MAX_ADJUST = 5_000_000          # cents: $50,000 per manual adjustment
MAX_BROADCAST = 2000          # recipients per broadcast (Firestore free plan: 20,000 writes/day)


def _ip(request: Request) -> str:
    return client_ip(request)


async def _audit(staff, action, target_type=None, target_id=None, detail=None, request: Request | None = None):
    await run_in_threadpool(svc.audit, staff, action, target_type, target_id, detail or {},
                            _ip(request) if request else None)


async def _call(fn, *args):
    try:
        return await run_in_threadpool(fn, *args)
    except (TournamentError, ProofError, StaffError) as e:
        raise HTTPException(e.http, e.code) from None


# ───────────── overview ─────────────
_overview: tuple[float, dict] | None = None


def _count(q) -> int:
    return q.count().get()[0][0].value


def _build_overview() -> dict:
    fs = db.get_db()
    return {
        "users": _count(fs.collection(db.USERS)),
        "open_tickets": _count(fs.collection(db.SUPPORT_TICKETS).where("status", "==", "open")),
        "waiting_tickets": _count(fs.collection(db.SUPPORT_TICKETS).where("status", "==", "in_progress")),
        "pending_proofs": _count(fs.collection(db.MATCH_PROOFS).where("status", "==", "pending")),
        "upcoming_tournaments": _count(fs.collection(db.TOURNAMENTS).where("status", "==", "upcoming")),
        "live_tournaments": _count(fs.collection(db.TOURNAMENTS).where("status", "==", "live")),
        "pending_referrals": _count(fs.collection(db.REFERRALS).where("status", "==", "pending")),
        "pending_deposits": _count(fs.collection(db.DEPOSITS).where("status", "==", "pending")),
        "pending_withdrawals": _count(fs.collection(db.WITHDRAWALS).where("status", "==", "pending")),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/overview")
async def overview(staff: dict = Depends(require("overview.read"))):
    global _overview
    if _overview is None or _overview[0] < time.monotonic():        # 60 s cache: saves free-plan reads
        _overview = (time.monotonic() + 60, await run_in_threadpool(_build_overview))
    return _overview[1]


# ───────────── dashboard: counters, today, recent activity ─────────────
@router.get("/dashboard")
async def dashboard(staff: dict = Depends(require("overview.read"))):
    """One call for the Home page and the red badges. Cached 45 s (and dropped when a new event arrives)."""
    return await run_in_threadpool(staff_events.dashboard)


# ───────────── users and wallets ─────────────
def _ts(v):
    return v.isoformat() if hasattr(v, "isoformat") else None


def _user_row(uid: str, d: dict) -> dict:
    ts = d.get("created_at")
    return {"uid": d.get("uid", uid), "player_id": d.get("player_id"), "username": d.get("username"),
            "first_name": d.get("first_name"), "status": d.get("status"), "ff_uid": d.get("ff_uid"),
            "bot_started": d.get("bot_started"), "bot_blocked": d.get("bot_blocked"),
            "notice_accepted": bool(d.get("notice_ack_version")),
            "ban_reason": d.get("ban_reason"), "banned_at": _ts(d.get("banned_at")), "banned_by": d.get("banned_by"),
            "last_seen_at": _ts(d.get("last_seen_at")),
            "created_at": ts.isoformat() if hasattr(ts, "isoformat") else None}


def _search_users(q: str) -> list[dict]:
    fs = db.get_db()
    q = q.strip().lstrip("@")
    users = fs.collection(db.USERS)
    if re.fullmatch(r"(?i)ga[0-9]{6,}", q):
        docs = list(users.where("player_id", "==", q.upper()).limit(5).stream())
    elif re.fullmatch(r"[0-9]{5,15}", q):
        by_id = users.document(q).get()
        docs = [by_id] if by_id.exists else list(users.where("ff_uid", "==", q).limit(5).stream())
    else:
        docs = list(users.where("username", "==", q).limit(5).stream())
    return [_user_row(s.id, s.to_dict()) for s in docs]


USERS_PAGE = 40


def _list_users(status: str, after: str | None, limit: int) -> dict:
    """ALL players, newest first, 40 at a time (the screen loads the next page when you scroll).
    Index-free: the 'all' tab orders by one field; the banned tab is small, so it is sorted here."""
    from firebase_admin import firestore

    fs = db.get_db()
    users = fs.collection(db.USERS)
    if status in ("banned", "suspended"):
        rows = [_user_row(s.id, s.to_dict()) for s in users.where("status", "==", status).limit(500).stream()]
        rows.sort(key=lambda r: r["banned_at"] or r["created_at"] or "", reverse=True)
        return {"items": rows, "next": None, "total": len(rows)}
    q = users.order_by("created_at", direction=firestore.Query.DESCENDING)
    if after:
        cur = users.document(after).get()
        if cur.exists:
            q = q.start_after(cur)
    docs = list(q.limit(limit + 1).stream())
    more = len(docs) > limit
    docs = docs[:limit]
    return {"items": [_user_row(s.id, s.to_dict()) for s in docs],
            "next": docs[-1].id if more and docs else None}


@router.get("/users/list")
async def list_users(status: str = Query("all", pattern="^(all|banned|suspended)$"),
                     after: str | None = Query(default=None, pattern=r"^[0-9]{1,20}$"),
                     limit: int = Query(USERS_PAGE, ge=10, le=100),
                     staff: dict = Depends(require("users.read"))):
    return await run_in_threadpool(_list_users, status, after, limit)


@router.get("/users")
async def search_users(q: str = Query(min_length=3, max_length=40), staff: dict = Depends(require("users.read"))):
    return {"items": await run_in_threadpool(_search_users, q)}


@router.get("/users/{uid}")
async def user_detail(uid: int, staff: dict = Depends(require("users.read"))):
    def _load():
        snap = db.get_db().collection(db.USERS).document(str(uid)).get()
        if not snap.exists:
            raise HTTPException(404, "user_not_found")
        return {"user": _user_row(str(uid), snap.to_dict()), "balances": wallet.get_balances(uid),
                "ledger": wallet.list_history(uid, 30),
                "registrations": tournaments.my_registrations(uid)}
    out = await run_in_threadpool(_load)
    for row in out["ledger"]:
        if hasattr(row.get("created_at"), "isoformat"):
            row["created_at"] = row["created_at"].isoformat()
    return out


class UserStatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = Field(pattern="^(active|suspended|banned)$")
    reason: str = Field(min_length=3, max_length=200)


@router.post("/users/{uid}/status")
async def set_user_status(uid: int, body: UserStatusIn, request: Request, staff: dict = Depends(require("users.manage"))):
    await _audit(staff, "user.status", "user", str(uid), {"status": body.status, "reason": body.reason}, request)

    def _apply():
        from firebase_admin import firestore

        ref = db.get_db().collection(db.USERS).document(str(uid))
        snap = ref.get()
        if not snap.exists:
            raise HTTPException(404, "user_not_found")
        who = staff_events.who(snap.to_dict(), uid)
        if body.status == "active":
            ref.update({"status": "active", "ban_reason": None, "banned_at": None, "banned_by": None})
        else:
            ref.update({"status": body.status, "ban_reason": body.reason, "banned_at": firestore.SERVER_TIMESTAMP,
                        "banned_by": staff.get("display_name") or staff.get("email")})
        invalidate_user(uid)
        word = {"banned": "ব্যান", "suspended": "সাময়িক বন্ধ", "active": "আনব্যান"}[body.status]
        staff_events.record("ban", f"{who} — {word} ({staff.get('display_name') or 'টিম'}): {body.reason}", uid=uid)
        if body.status == "active":
            notifications.notify(uid, "account", "অ্যাকাউন্ট আবার চালু", "Account restored",
                                 "আপনার অ্যাকাউন্ট আবার চালু করা হয়েছে। আপনি সব সেবা ব্যবহার করতে পারবেন।",
                                 "Your account has been restored. You can use every service again.",
                                 force_telegram=True)
        else:
            notifications.notify(uid, "account", "অ্যাকাউন্টের অবস্থা বদলেছে", "Account status changed",
                                 "আপনার অ্যাকাউন্টের অবস্থা বদলানো হয়েছে। আপনি শুধু সাপোর্টে যোগাযোগ করতে পারবেন।",
                                 "Your account status has changed. You can only contact Support.",
                                 force_telegram=True)
    await run_in_threadpool(_apply)
    return {"ok": True, "status": body.status}


class AdjustIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    direction: str = Field(pattern="^(credit|debit)$")
    amount_usd: str = Field(min_length=1, max_length=12, description="e.g. 12.50")
    reason: str = Field(min_length=3, max_length=200)
    request_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9\-]+$")


@router.post("/users/{uid}/adjust")
async def adjust_wallet(uid: int, body: AdjustIn, request: Request, staff: dict = Depends(require("wallet.adjust"))):
    """Management only. `request_id` makes a double click safe: the same id can only apply once."""
    try:
        cents = money.parse_usd(body.amount_usd)
    except money.MoneyError:
        raise HTTPException(400, "invalid_amount") from None
    if cents == 0 or cents > MAX_ADJUST:
        raise HTTPException(400, "invalid_amount")
    signed = cents if body.direction == "credit" else -cents
    await _audit(staff, "wallet.adjust", "user", str(uid),
                 {"cents": signed, "reason": body.reason, "request_id": body.request_id}, request)
    res = await run_in_threadpool(
        lambda: wallet.apply_tx(uid, "balance", signed, "staff_adjust", key=f"staff_adjust_{body.request_id}",
                                note=body.reason, staff_id=staff["id"]))
    if res.applied:
        await run_in_threadpool(
            notifications.notify, uid, "wallet", "ব্যালেন্স আপডেট", "Balance updated",
            "আপনার ব্যালেন্স আপডেট করা হয়েছে। ওয়ালেটে বিস্তারিত দেখুন।",
            "Your balance was updated. See the Wallet for details.")
    return {"applied": res.applied, "balance_after": res.balance_after}


@router.post("/users/{uid}/reset-ff-uid")
async def reset_ff_uid(uid: int, request: Request, staff: dict = Depends(require("users.manage"))):
    await _audit(staff, "user.reset_ff_uid", "user", str(uid), {}, request)
    await _call(tournaments.reset_ff_uid, uid)
    return {"ok": True}


# ───────────── tournaments, rooms, participants ─────────────
class TournamentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title_bn: str = Field(min_length=3, max_length=80)
    title_en: str = Field(min_length=3, max_length=80)
    player_count: int = Field(strict=True)
    # Amounts are typed in US dollars (e.g. "1.50") and stored as cents.
    entry_usd: str = Field(default="0", max_length=12)
    prize_usd: str = Field(default="0", max_length=12)
    kill_usd: str = Field(default="0", max_length=12)
    booyah_usd: str = Field(default="0", max_length=12)
    rules_bn: str = Field(max_length=3000, default="")
    rules_en: str = Field(max_length=3000, default="")
    starts_at: datetime
    max_rooms: int = Field(ge=1, le=100, default=25)
    game_id: str = Field(default="freefire", pattern="^(freefire|ludo)$")


class LudoBulkIn(BaseModel):
    """Several Ludo King matches at once: `count` matches, the first at starts_at, then one every interval."""
    model_config = ConfigDict(extra="forbid")
    title_bn: str = Field(min_length=3, max_length=70)
    title_en: str = Field(min_length=3, max_length=70)
    entry_usd: str = Field(default="0.77", max_length=12)
    prize_usd: str = Field(default="2.31", max_length=12)
    rules_bn: str = Field(max_length=3000, default="")
    rules_en: str = Field(max_length=3000, default="")
    starts_at: datetime
    count: int = Field(strict=True, ge=1, le=tournaments.LUDO_MAX_BATCH)
    interval_minutes: int = Field(strict=True, ge=1, le=240)


class CredentialsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    room_id: str = Field(min_length=3, max_length=40)
    room_password: str = Field(default="", max_length=40)       # Ludo rooms have no password


class StatusChangeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = Field(pattern="^(live|completed)$")


class CancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=3, max_length=300)


_TID = re.compile(r"^T[0-9]{5,8}$")
_ROOM = re.compile(r"^T[0-9]{5,8}-R[0-9]{1,3}$")


def _tid(v: str) -> str:
    if not _TID.match(v):
        raise HTTPException(404, "tournament_not_found")
    return v


@router.get("/tournaments")
async def list_tournaments(staff: dict = Depends(require("tournaments.read"))):
    return {"items": await run_in_threadpool(tournaments.list_all_for_staff)}


@router.post("/tournaments", status_code=201)
async def create_tournament(body: TournamentIn, request: Request, staff: dict = Depends(require("tournaments.create"))):
    if body.starts_at.tzinfo is None:
        raise HTTPException(400, "starts_at_needs_timezone")
    await _audit(staff, "tournament.create", "tournament", None,
                 {"title": body.title_en, "game": body.game_id, "players": body.player_count, "entry_usd": body.entry_usd}, request)
    data = body.model_dump()
    try:
        for name in ("entry", "prize", "kill", "booyah"):
            data[f"{name}_cents"] = money.parse_usd(data.pop(f"{name}_usd"))
    except money.MoneyError:
        raise HTTPException(400, "invalid_amount") from None
    tid = await _call(tournaments.create_tournament, staff["id"], data)
    return {"id": tid}


@router.post("/tournaments/bulk", status_code=201)
async def create_ludo_bulk(body: LudoBulkIn, request: Request, staff: dict = Depends(require("tournaments.create"))):
    """Creates many Ludo King matches in one go (for example 50 matches, one every 15 minutes)."""
    if body.starts_at.tzinfo is None:
        raise HTTPException(400, "starts_at_needs_timezone")
    try:
        entry, prize = money.parse_usd(body.entry_usd), money.parse_usd(body.prize_usd)
    except money.MoneyError:
        raise HTTPException(400, "invalid_amount") from None
    await _audit(staff, "tournament.create_bulk", "tournament", None,
                 {"game": "ludo", "count": body.count, "interval": body.interval_minutes,
                  "entry_cents": entry, "prize_cents": prize}, request)
    data = {"game_id": "ludo", "title_bn": body.title_bn, "title_en": body.title_en, "entry_cents": entry,
            "prize_cents": prize, "booyah_cents": prize, "rules_bn": body.rules_bn, "rules_en": body.rules_en,
            "starts_at": body.starts_at, "player_count": tournaments.LUDO_PLAYERS}
    return await _call(tournaments.create_many, staff["id"], data, body.count, body.interval_minutes)


@router.get("/tournaments/{tid}/participants")
async def participants(tid: str, staff: dict = Depends(require("tournaments.read"))):
    """Who is playing in which room, with every detail needed to check the lobby."""
    # Room-only admins see the rooms (to set the Room ID) but not the players' personal details.
    can_see_players = svc.has_permission(staff["role"], "users.read")
    return {"participants": (await run_in_threadpool(tournaments.participants_for_staff, _tid(tid))) if can_see_players else [],
            "rooms": await run_in_threadpool(tournaments.rooms_for_staff, tid)}


class TournamentEditIn(BaseModel):
    """Every field is optional: send only what you want to change. Allowed only before the match starts."""
    model_config = ConfigDict(extra="forbid")
    title_bn: str | None = Field(default=None, max_length=80)
    title_en: str | None = Field(default=None, max_length=80)
    entry_usd: str | None = Field(default=None, max_length=12)
    prize_usd: str | None = Field(default=None, max_length=12)
    kill_usd: str | None = Field(default=None, max_length=12)
    booyah_usd: str | None = Field(default=None, max_length=12)
    starts_at: datetime | None = None
    player_count: int | None = Field(default=None, strict=True)
    max_rooms: int | None = Field(default=None, strict=True)
    rules_bn: str | None = Field(default=None, max_length=3000)
    rules_en: str | None = Field(default=None, max_length=3000)


@router.patch("/tournaments/{tid}")
async def edit_tournament(tid: str, body: TournamentEditIn, request: Request, staff: dict = Depends(require("tournaments.manage"))):
    """Edit a match (fee, prizes, time, title, rules...). Only while it is still upcoming."""
    changes: dict = {}
    try:
        for name in ("entry", "prize", "kill", "booyah"):
            v = getattr(body, f"{name}_usd")
            if v is not None:
                changes[f"{name}_cents"] = money.parse_usd(v)
    except money.MoneyError:
        raise HTTPException(400, "invalid_amount") from None
    if body.starts_at is not None:
        if body.starts_at.tzinfo is None:
            raise HTTPException(400, "starts_at_needs_timezone")
        changes["starts_at"] = body.starts_at
    for k in ("title_bn", "title_en", "player_count", "max_rooms", "rules_bn", "rules_en"):
        if getattr(body, k) is not None:
            changes[k] = getattr(body, k)
    await _audit(staff, "tournament.edit", "tournament", _tid(tid),
                 {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in changes.items() if not k.startswith("rules")}, request)
    return await _call(tournaments.update_tournament, tid, changes)


@router.post("/tournaments/{tid}/status")
async def change_status(tid: str, body: StatusChangeIn, request: Request, staff: dict = Depends(require("tournaments.manage"))):
    await _audit(staff, "tournament.status", "tournament", _tid(tid), {"status": body.status}, request)
    await _call(tournaments.set_status, tid, body.status)
    return {"ok": True}


class DeleteManyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[str] = Field(min_length=1, max_length=100)
    force: bool = False


@router.post("/tournaments/delete-many")
async def delete_many(body: DeleteManyIn, request: Request, staff: dict = Depends(require("tournaments.manage"))):
    """Deletes the match records for good (rooms, registrations). Wallets and ledgers are NOT touched."""
    ids = [_tid(i) for i in body.ids]
    await _audit(staff, "tournament.delete", "tournament", ",".join(ids[:5]) + ("…" if len(ids) > 5 else ""),
                 {"count": len(ids), "force": body.force}, request)
    return await _call(tournaments.delete_tournaments, ids, body.force)


@router.post("/tournaments/{tid}/cancel")
async def cancel(tid: str, body: CancelIn, request: Request, staff: dict = Depends(require("tournaments.manage"))):
    await _audit(staff, "tournament.cancel", "tournament", _tid(tid), {"reason": body.reason}, request)
    return await _call(tournaments.cancel_tournament, tid, body.reason)


@router.post("/rooms/{room_code}/credentials")
async def room_credentials(room_code: str, body: CredentialsIn, request: Request,
                           staff: dict = Depends(require("rooms.manage"))):
    if not _ROOM.match(room_code):
        raise HTTPException(404, "room_not_found")
    await _audit(staff, "room.credentials", "room", room_code, {}, request)      # the password is NOT logged
    await _call(tournaments.set_room_credentials, room_code, body.room_id, body.room_password)
    return {"ok": True}


# ───────────── proofs ─────────────
class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: str = Field(pattern="^(approve|reject|reopen)$")
    reason: str | None = Field(default=None, max_length=300)
    verified_kills: int | None = Field(default=None, ge=0, le=proofs.MAX_KILLS, strict=True)
    verified_booyah: bool | None = None


@router.get("/proofs")
async def list_proofs(status: str = Query("pending", pattern="^(pending|approved|rejected)$"),
                      staff: dict = Depends(require("proofs.review"))):
    return {"items": await _call(proofs.list_for_review, status)}


@router.post("/proofs/{proof_id}/review")
async def review_proof(proof_id: str, body: ReviewIn, request: Request, staff: dict = Depends(require("proofs.review"))):
    if not re.fullmatch(r"M-T[0-9]{5,8}-[0-9]{1,3}__[0-9]{1,15}", proof_id):
        raise HTTPException(404, "proof_not_found")
    await _audit(staff, f"proof.{body.decision}", "proof", proof_id,
                 {"reason": body.reason, "kills": body.verified_kills, "booyah": body.verified_booyah}, request)
    return await _call(proofs.review, proof_id, staff["id"], body.decision, body.reason,
                       body.verified_kills, body.verified_booyah)


# ───────────── notifications ─────────────
class NotifyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    audience: str = Field(pattern="^(user|all)$")
    player_id: str | None = Field(default=None, pattern=r"^GA[0-9]{6,}$")
    category: str = Field(default="announcement", pattern="^(announcement|bonus)$")
    title_bn: str = Field(min_length=2, max_length=100)
    title_en: str = Field(min_length=2, max_length=100)
    body_bn: str = Field(min_length=2, max_length=1500)
    body_en: str = Field(min_length=2, max_length=1500)
    channel: bool = False          # also post it to the public Telegram channel


_jobs: dict[str, dict] = {}


def _broadcast(job_id: str, p: dict) -> None:
    job = _jobs[job_id]
    fs = db.get_db()
    last = None
    try:
        while job["done"] < MAX_BROADCAST:
            q = fs.collection(db.USERS).where("status", "==", "active").limit(200)
            if last is not None:
                q = q.start_after(last)
            snaps = list(q.stream())
            if not snaps:
                break
            for s in snaps:
                if job["done"] >= MAX_BROADCAST:
                    break
                notifications.notify(int(s.id), p["category"], p["title_bn"], p["title_en"],
                                     p["body_bn"], p["body_en"], user=s.to_dict())
                job["done"] += 1
            last = snaps[-1]
        job["state"] = "finished"
    except Exception:                                              # noqa: BLE001
        log.exception("Broadcast %s failed", job_id)
        job["state"] = "failed"


@router.post("/notify")
async def notify(body: NotifyIn, request: Request, staff: dict = Depends(require("notify.send"))):
    p = body.model_dump()
    await _audit(staff, "notify.send", "audience", body.audience,
                 {"player_id": body.player_id, "category": body.category, "title": body.title_en}, request)
    if body.audience == "user":
        if not body.player_id:
            raise HTTPException(400, "player_id_required")
        rows = await run_in_threadpool(_search_users, body.player_id)
        if not rows:
            raise HTTPException(404, "user_not_found")
        await run_in_threadpool(notifications.notify, rows[0]["uid"], p["category"], p["title_bn"],
                                p["title_en"], p["body_bn"], p["body_en"])
        return {"sent_to": 1}
    job_id = uuid.uuid4().hex[:12]
    if body.channel:
        from app.services import channel
        channel.enqueue(f"ann_{job_id}", channel.announcement_post(p["title_bn"], p["body_bn"]))
    _jobs[job_id] = {"state": "running", "done": 0, "limit": MAX_BROADCAST}
    threading.Thread(target=_broadcast, args=(job_id, p), daemon=True).start()
    return {"job_id": job_id, "limit": MAX_BROADCAST}


@router.get("/notify/jobs/{job_id}")
def notify_job(job_id: str, staff: dict = Depends(require("notify.send"))):
    job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "job_not_found")
    return job


# ───────────── referrals ─────────────
class ReferralDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: str = Field(pattern="^(approve|reject)$")
    reason: str = Field(min_length=3, max_length=200)


@router.get("/referrals")
async def list_referrals(status: str = Query("pending", pattern="^(pending|qualified|rejected)$"),
                         staff: dict = Depends(require("referrals.manage"))):
    def _load():
        q = db.get_db().collection(db.REFERRALS).where("status", "==", status).limit(100)
        out = []
        for s in q.stream():
            d = s.to_dict()
            ts = d.get("created_at")
            out.append({"referred_uid": s.id, "referrer_id": d["referrer_id"], "flags": d.get("flags", []),
                        "display": d.get("display"), "reward_cents": d.get("reward_cents", 0),
                        "created_at": ts.isoformat() if hasattr(ts, "isoformat") else None})
        return out
    return {"items": await run_in_threadpool(_load)}


@router.post("/referrals/{referred_uid}/decision")
async def decide_referral(referred_uid: int, body: ReferralDecisionIn, request: Request,
                          staff: dict = Depends(require("referrals.manage"))):
    await _audit(staff, f"referral.{body.decision}", "referral", str(referred_uid), {"reason": body.reason}, request)

    def _apply():
        from firebase_admin import firestore
        ref = db.get_db().collection(db.REFERRALS).document(str(referred_uid))
        snap = ref.get()
        if not snap.exists:
            raise HTTPException(404, "referral_not_found")
        d = snap.to_dict()
        if d["status"] != "pending":
            raise HTTPException(409, "referral_not_pending")
        if body.decision == "approve":
            reward = appconfig.referral_reward_cents()
            if reward > 0:
                wallet.apply_tx(d["referrer_id"], "balance", reward, "referral",
                                key=f"referral_{referred_uid}", ref_type="referral", ref_id=str(referred_uid))
            ref.update({"status": "qualified", "reward_cents": reward,
                        "qualified_at": firestore.SERVER_TIMESTAMP, "reviewed_by": staff["id"]})
        else:
            ref.update({"status": "rejected", "reviewed_by": staff["id"], "reject_reason": body.reason})
    await run_in_threadpool(_apply)
    return {"ok": True}


# ───────────── staff accounts (management only) ─────────────
class AccountIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=5, max_length=254)
    display_name: str = Field(min_length=2, max_length=60)
    role: str = Field(pattern="^(management|admin|operations|support|team)$")
    password: str = Field(min_length=svc.MIN_PASSWORD, max_length=200)
    telegram_id: int | None = Field(default=None, strict=True)


class AccountUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str | None = Field(default=None, pattern="^(management|admin|operations|support|team)$")
    is_active: bool | None = None
    telegram_id: int | None = Field(default=None, strict=True)
    clear_telegram: bool = False


@router.get("/accounts")
async def accounts(staff: dict = Depends(require("staff.manage"))):
    return {"items": await run_in_threadpool(svc.list_accounts)}


@router.post("/accounts", status_code=201)
async def create_account(body: AccountIn, request: Request, staff: dict = Depends(require("staff.manage"))):
    await _audit(staff, "staff.create", "staff", None, {"email": body.email, "role": body.role}, request)
    new_id = await _call(svc.create_account, body.email, body.display_name, body.role, body.password)
    if body.telegram_id is not None:
        await _call(svc.update_account, new_id, staff["id"], None, None, body.telegram_id, False)
    return {"id": new_id}


@router.patch("/accounts/{staff_id}")
async def update_account(staff_id: str, body: AccountUpdateIn, request: Request, staff: dict = Depends(require("staff.manage"))):
    if not re.fullmatch(r"[A-Za-z0-9]{10,40}", staff_id):
        raise HTTPException(404, "staff_not_found")
    await _audit(staff, "staff.update", "staff", staff_id, body.model_dump(exclude_none=True), request)
    return await _call(svc.update_account, staff_id, staff["id"], body.role, body.is_active,
                       body.telegram_id, body.clear_telegram)


# ───────────── audit log (management only) ─────────────
@router.get("/audit")
async def audit_log(limit: int = Query(50, ge=1, le=200), before: datetime | None = None,
                    staff: dict = Depends(require("audit.read"))):
    return {"items": await run_in_threadpool(svc.list_audit, limit, before)}


# ───────────── app settings (management only) ─────────────
class AppSettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    signup_bonus_usd: str | None = Field(default=None, max_length=12)
    referral_reward_usd: str | None = Field(default=None, max_length=12)
    rules_bn: str | None = Field(default=None, max_length=4000)
    rules_en: str | None = Field(default=None, max_length=4000)
    ludo_rules_bn: str | None = Field(default=None, max_length=4000)
    ludo_rules_en: str | None = Field(default=None, max_length=4000)


@router.get("/app-settings")
async def get_app_settings(staff: dict = Depends(require("settings.manage"))):
    return await run_in_threadpool(appconfig.get)


@router.post("/app-settings")
async def set_app_settings(body: AppSettingsIn, request: Request, staff: dict = Depends(require("settings.manage"))):
    changes = {}
    try:
        if body.signup_bonus_usd is not None:
            changes["signup_bonus_cents"] = money.parse_usd(body.signup_bonus_usd)
        if body.referral_reward_usd is not None:
            changes["referral_reward_cents"] = money.parse_usd(body.referral_reward_usd)
        if body.rules_bn is not None:
            changes["rules_bn"] = body.rules_bn
        if body.rules_en is not None:
            changes["rules_en"] = body.rules_en
        if body.ludo_rules_bn is not None:
            changes["ludo_rules_bn"] = body.ludo_rules_bn
        if body.ludo_rules_en is not None:
            changes["ludo_rules_en"] = body.ludo_rules_en
    except money.MoneyError:
        raise HTTPException(400, "invalid_amount") from None
    await _audit(staff, "settings.app", "system_settings", "app", changes, request)
    try:
        return await run_in_threadpool(appconfig.update, changes, staff["id"])
    except ValueError:
        raise HTTPException(400, "invalid_setting") from None
