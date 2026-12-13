# app/routers/referrals.py
"""Referral dashboard and qualification. The reward (USD cents) is set by management in the dashboard; 0 = off.

A referral is created when the invited person first opens the app. It QUALIFIES (and the inviter
gets points) only after the invited account has been genuinely used: bot started, at least 24 hours
old, and at least 3 paid tournament entries. Rapid-fire invitations are held for manual review.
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
from app.core import money
from app.services import appconfig, notifications, wallet

log = logging.getLogger("game_arena.referrals")
router = APIRouter(prefix="/api/v1/referrals", tags=["referrals"])

MIN_ACCOUNT_AGE = timedelta(hours=24)
MIN_GAME_ACTIONS = 3
BURST_LIMIT = 10                      # invitations accepted within one hour before a review is needed
MAX_CHECKS_PER_VIEW = 10
ACTION_KINDS = ("ff_entry",)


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
            reward = appconfig.referral_reward_cents()
            if reward > 0:
                wallet.apply_tx(uid, "balance", reward, "referral", key=f"referral_{d.id}",
                                ref_type="referral", ref_id=d.id)
            d.reference.update({"status": "qualified", "reward_cents": reward,
                                "qualified_at": firestore.SERVER_TIMESTAMP})
            r.update({"status": "qualified", "reward_cents": reward})
            if reward > 0:
                notifications.notify(
                    uid, "bonus", "রেফারেল পুরস্কার", "Referral reward",
                    f"আপনার আমন্ত্রিত বন্ধু সক্রিয় হয়েছে। আপনি {money.format_usd(reward)} পেয়েছেন।",
                    f"Your invited friend is now active. You earned {money.format_usd(reward)}.")
    rows = []
    for d in docs:
        r = d.to_dict()
        rows.append({"name": r.get("display", "Player"), "status": r["status"],
                     "reward_cents": r.get("reward_cents", 0),
                     "under_review": bool(r.get("flags")),
                     "joined_at": r["created_at"].isoformat() if r.get("created_at") else None})
    return {"items": rows, "qualified": sum(1 for x in rows if x["status"] == "qualified"),
            "pending": sum(1 for x in rows if x["status"] == "pending")}


@router.get("")
async def dashboard(user: dict = Depends(rate_limit_user("referral_view", 6, 60))):
    data = await run_in_threadpool(_refresh, user["uid"])
    return {
        "code": user["referral_code"], "link": referral_link(user["referral_code"]),
        "reward_cents_each": appconfig.referral_reward_cents(), "total_invited": len(data["items"]),
        "qualified": data["qualified"], "pending": data["pending"], "items": data["items"],
        "rules": {
            "bn": f"আপনার বন্ধু অ্যাকাউন্ট খোলার ২৪ ঘণ্টা পরে অন্তত {MIN_GAME_ACTIONS}টি টুর্নামেন্টে যোগ দিলে রেফারেল সফল হয়। "
                  "একই ব্যক্তির একাধিক অ্যাকাউন্ট বা নকল আমন্ত্রণে কিছু দেওয়া হবে না।",
            "en": f"A referral counts when your friend's account is 24 hours old and has joined at least {MIN_GAME_ACTIONS} "
                  "tournaments. Duplicate accounts or fake invitations earn nothing.",
        },
               }
