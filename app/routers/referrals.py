# app/routers/referrals.py
"""Referral dashboard. The reward is FIXED in code (money.REFERRAL_REWARD_CENTS) and is paid at once, with no
other condition, when a brand-new account opens the app through the inviter's link (see services/referral.py).
One referral per phone. The old 24-hour / 3-tournament rule is gone."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool

from app import db
from app.config import settings
from app.deps import rate_limit_user
from app.core import money
from app.services import appconfig, notifications, wallet  # noqa: F401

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


def _list(uid: int) -> dict:
    """Read-only list of the people this player invited. The reward is paid at once when the friend first opens the app."""
    fs = db.get_db()
    docs = list(fs.collection(db.REFERRALS).where("referrer_id", "==", uid).limit(500).stream())
    docs.sort(key=lambda d: d.to_dict().get("created_at") or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    rows = []
    for d in docs:
        r = d.to_dict()
        rows.append({"name": r.get("display", "Player"), "status": r["status"],
                     "reward_cents": r.get("reward_cents", 0),
                     "under_review": False,
                     "joined_at": r["created_at"].isoformat() if r.get("created_at") else None})
    return {"items": rows[:100], "qualified": sum(1 for x in rows if x["status"] == "qualified"),
            "pending": sum(1 for x in rows if x["status"] == "pending"),
            "rejected": sum(1 for x in rows if x["status"] == "rejected"),
            "earned_cents": sum(int(x["reward_cents"]) for x in rows)}


@router.get("")
async def dashboard(user: dict = Depends(rate_limit_user("referral_view", 20, 60))):
    data = await run_in_threadpool(_list, user["uid"])
    reward = money.REFERRAL_REWARD_CENTS
    each_bn = f"{money.format_usd(reward)} (≈ ৳{money.cents_to_bdt(reward):.2f})"
    return {
        "code": user["referral_code"], "link": referral_link(user["referral_code"]),
        "reward_cents_each": reward, "total_invited": len(data["items"]),
        "qualified": data["qualified"], "pending": data["pending"], "rejected": data["rejected"],
        "earned_cents": data["earned_cents"], "items": data["items"],
        "rules": {
            "bn": f"আপনার লিংক থেকে নতুন বন্ধু প্রথমবার অ্যাপ খুললেই আপনি পাবেন {each_bn}, কোনো শর্ত নেই। "
                  "একটি ফোনে একবারই রেফার করা যায়: একই ফোনে আবার নতুন অ্যাকাউন্ট খুললে কিছু মিলবে না। "
                  "বন্ধু আগে থেকে অ্যাপ ব্যবহার করে থাকলে রেফার হবে না।",
            "en": f"When a new friend opens the app for the first time through your link you get {money.format_usd(reward)}, no conditions. "
                  "Only one referral per phone: a new account on the same phone earns nothing. "
                  "Friends who already used the app cannot be referred.",
        },
             }
