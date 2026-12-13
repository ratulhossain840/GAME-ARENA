# app/routers/referrals.py
"""Referral dashboard and qualification (non-cash reward points only).

A referral is created when the invited person first opens the app. It QUALIFIES (and the inviter
gets points) only after the invited account has been genuinely used: bot started, at least 24 hours
old, and at least 3 virtual-coin game actions. Rapid-fire invitations are held for manual review.
Device fingerprints are deliberately NOT used as proof of identity.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool

from app import db
from app.config import settings
from app.deps import rate_limit_user
from app.services import notifications, wallet

log = logging.getLogger("game_arena.referrals")
router = APIRouter(prefix="/api/v1/referrals", tags=["referrals"])

REWARD_POINTS = 50
MIN_ACCOUNT_AGE = timedelta(hours=24)
MIN_GAME_ACTIONS = 3
BURST_LIMIT = 10                      # invitations accepted within one hour before a review is needed
MAX_CHECKS_PER_VIEW = 10
ACTION_KINDS = ("plane_bet", "trade_open", "ff_entry")


def evaluate(*, created_at: datetime, now: datetime, bot_started: bool, actions: int,
             burst: bool) -> tuple[str, list[str]]:
    """Pure decision: ('qualified' | 'pending', flags)."""
    flags = []
    if burst:
        flags.append("burst_invites")
    if flags:
        return "pending", flags
    if not bot_started or now - created_at < MIN_ACCOUNT_AGE or actions < MIN_GAME_ACTIONS:
        return "pending", flags
    return "qualified", flags


def referral_link(code: str) -> str | None:
    return f"https://t.me/{settings.bot_username}?start=ref_{code}" if settings.bot_username else None


def _game_actions(fs, uid: int) -> int:
    total = 0
    for kind in ACTION_KINDS:
        q = fs.collection(db.LEDGER).where("uid", "==", uid).where("kind", "==", kind).limit(MIN_GAME_ACTIONS)
        total += sum(1 for _ in q.stream())
        if total >= MIN_GAME_ACTIONS:
            break
    return total


def _refresh(uid: int) -> dict:
    from firebase_admin import firestore

    fs = db.get_db()
    docs = list(fs.collection(db.REFERRALS).where("referrer_id", "==", uid).limit(200).stream())
    now = datetime.now(timezone.utc)
    last_hour = sum(1 for d in docs if (c := d.to_dict().get("created_at")) and now - c < timedelta(hours=1))
    burst = last_hour >= BURST_LIMIT
    checks = 0
    for d in docs:
        r = d.to_dict()
        if r["status"] != "pending" or checks >= MAX_CHECKS_PER_VIEW:
            continue
        checks += 1
        u = fs.collection(db.USERS).document(d.id).get()
        if not u.exists:
            continue
        user = u.to_dict()
        status, flags = evaluate(created_at=user["created_at"], now=now,
                                 bot_started=bool(user.get("bot_started")),
                                 actions=_game_actions(fs, int(d.id)), burst=burst)
        if flags != r.get("flags", []):
            d.reference.update({"flags": flags})
            r["flags"] = flags
        if status == "qualified":
            wallet.apply_tx(uid, "reward_pts", REWARD_POINTS, "referral", key=f"referral_{d.id}",
                            ref_type="referral", ref_id=d.id)
            d.reference.update({"status": "qualified", "reward_points": REWARD_POINTS,
                                "qualified_at": firestore.SERVER_TIMESTAMP})
            r.update({"status": "qualified", "reward_points": REWARD_POINTS})
            notifications.notify(
                uid, "bonus", "রেফারেল পুরস্কার", "Referral reward",
                f"আপনার আমন্ত্রিত বন্ধু সক্রিয় হয়েছে। আপনি {REWARD_POINTS} রিওয়ার্ড পয়েন্ট পেয়েছেন।",
                f"Your invited friend is now active. You earned {REWARD_POINTS} reward points.")
    rows = []
    for d in docs:
        r = d.to_dict()
        rows.append({"name": r.get("display", "Player"), "status": r["status"],
                     "reward_points": r.get("reward_points", 0),
                     "under_review": bool(r.get("flags")),
                     "joined_at": r["created_at"].isoformat() if r.get("created_at") else None})
    return {"items": rows, "qualified": sum(1 for x in rows if x["status"] == "qualified"),
            "pending": sum(1 for x in rows if x["status"] == "pending")}


@router.get("")
async def dashboard(user: dict = Depends(rate_limit_user("referral_view", 6, 60))):
    data = await run_in_threadpool(_refresh, user["uid"])
    return {
        "code": user["referral_code"], "link": referral_link(user["referral_code"]),
        "reward_points_each": REWARD_POINTS, "total_invited": len(data["items"]),
        "qualified": data["qualified"], "pending": data["pending"], "items": data["items"],
        "rules": {
            "bn": f"আপনার বন্ধু অ্যাকাউন্ট খোলার ২৪ ঘণ্টা পরে অন্তত {MIN_GAME_ACTIONS}টি গেম খেললে আপনি "
                  f"{REWARD_POINTS} রিওয়ার্ড পয়েন্ট পাবেন। একই ব্যক্তির একাধিক অ্যাকাউন্ট বা নকল আমন্ত্রণে পয়েন্ট দেওয়া হবে না। "
                  "রিওয়ার্ড পয়েন্ট নগদ টাকায় রূপান্তরযোগ্য নয়।",
            "en": f"You earn {REWARD_POINTS} reward points when your friend has played at least {MIN_GAME_ACTIONS} "
                  "games and the account is 24 hours old. Duplicate accounts or fake invitations earn nothing. "
                  "Reward points cannot be exchanged for cash.",
        },
                                           }
