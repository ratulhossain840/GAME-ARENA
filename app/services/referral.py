# app/services/referral.py
"""Instant referral reward.

When a brand-new account was invited with a referral link, the inviter gets a fixed reward at once.
No other conditions. One phone can be referred only once: the Mini App keeps a random device id in the
phone's storage; the first account that uses an id owns it, and a later NEW account with the same id
earns the inviter nothing. This stops one person making many accounts on one phone, but it is not a
perfect identity check (clearing app data or using another phone gives a new id).
"""
from __future__ import annotations

import hashlib
import logging
import re

from app import db
from app.core import money
from app.services import notifications, wallet

log = logging.getLogger("game_arena.referral")
_DEVICE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


def device_hash(device_id: str | None) -> str | None:
    if not device_id or not _DEVICE.match(device_id):
        return None
    return hashlib.sha256(("ga-device:" + device_id).encode()).hexdigest()


def claim_device(fs, dev_hash: str, uid: int) -> bool:
    """True when this phone belongs to `uid` (it was free, or already theirs)."""
    from firebase_admin import firestore
    from google.api_core.exceptions import AlreadyExists

    ref = fs.collection(db.DEVICES).document(dev_hash)
    try:
        ref.create({"first_uid": uid, "created_at": firestore.SERVER_TIMESTAMP})
        return True
    except AlreadyExists:
        return int((ref.get().to_dict() or {}).get("first_uid", -1)) == uid


def decide(*, has_referrer: bool, device_ok: bool | None) -> tuple[str, list[str]]:
    """Pure rule. device_ok: True = phone is free/own, False = phone already used by another account, None = no device id."""
    if not has_referrer:
        return "none", []
    if device_ok is None:
        return "rejected", ["no_device_id"]
    if not device_ok:
        return "rejected", ["same_device"]
    return "qualified", []


def on_login(fs, user: dict, device_id: str | None, is_new: bool) -> None:
    """Call after every login. Registers the phone once, and pays the referral for a new invited account."""
    from firebase_admin import firestore

    uid = int(user["uid"])
    dh = device_hash(device_id)
    referrer = user.get("referred_by") if is_new else None
    if not is_new and (user.get("device_registered") or dh is None):
        return
    ok = claim_device(fs, dh, uid) if dh else None
    if not is_new:
        fs.collection(db.USERS).document(str(uid)).update({"device_registered": bool(dh)})
        return
    if dh:
        fs.collection(db.USERS).document(str(uid)).update({"device_registered": True})
    status, flags = decide(has_referrer=bool(referrer), device_ok=ok)
    if status == "none":
        return
    ref = fs.collection(db.REFERRALS).document(str(uid))
    snap = ref.get()
    if not snap.exists or snap.to_dict().get("status") != "pending":      # already decided (parallel login)
        return
    if status == "rejected":
        ref.update({"status": "rejected", "flags": flags, "reward_cents": 0})
        return
    reward = money.REFERRAL_REWARD_CENTS
    wallet.apply_tx(int(referrer), "balance", reward, "referral", key=f"referral_{uid}", ref_type="referral", ref_id=str(uid))
    ref.update({"status": "qualified", "flags": [], "reward_cents": reward, "qualified_at": firestore.SERVER_TIMESTAMP})
    try:
        notifications.notify(
            int(referrer), "bonus", "রেফারেল পুরস্কার", "Referral reward",
            f"আপনার লিংক থেকে একজন বন্ধু যোগ দিয়েছে। আপনি {money.format_usd(reward)} (≈ ৳{money.cents_to_bdt(reward):.2f}) পেয়েছেন।",
            f"A friend joined with your link. You earned {money.format_usd(reward)}.", link="/referrals")
    except Exception:                                            # noqa: BLE001
        log.exception("Referral notice failed for %s", referrer)
