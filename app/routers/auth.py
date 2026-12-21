# app/routers/auth.py
"""Player login via Telegram initData, profile, and the safety-notice acknowledgement."""
from __future__ import annotations

import logging
import secrets
import time
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import db
from app.config import settings
from app.core.security import create_player_token
from app.core.telegram_auth import InitDataError, validate_init_data
from app.deps import current_user, invalidate_user, rate_limit_ip, rate_limit_user
from app.core import money
from app.services import appconfig, referral, staff_events, wallet

log = logging.getLogger("game_arena.auth")
router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

# Shown as a popup every time the Mini App opens. Bump the version when the text changes.
NOTICE = {
    "version": "2026-12-13",
    "title": {"bn": "সতর্ক বার্তা", "en": "Important Notice"},
    "points": {
        "bn": [
            "ফ্রি ফায়ার টুর্নামেন্টে বাইরের কোনো প্লেয়ার ঢোকালে আপনার আইডি স্থায়ীভাবে ব্যান করা হবে।",
            "টুর্নামেন্টের নিয়ম ভাঙলে কোনো পুরস্কার দেওয়া হবে না।",
            "প্রতিটি ম্যাচ আমাদের টিম খুব ভালোভাবে পর্যবেক্ষণ করে। কেউ চিটিং করলে পুরস্কার পাবেন না।",
            "সততার সাথে খেললে নির্ধারিত পুরস্কার পুরোপুরি পাবেন।",
            "GAME ARENA কোনোভাবেই Garena বা Free Fire-এর সাথে যুক্ত নয়।",
        ],
        "en": [
            "If you bring an outside player into a Free Fire tournament, your account will be permanently banned.",
            "Breaking the tournament rules means no reward will be given.",
            "Our team closely monitors every match. Anyone caught cheating will not receive a reward.",
            "Play honestly and you will receive the full announced reward.",
            "GAME ARENA is not affiliated with Garena or Free Fire in any way.",
        ],
    },
    "button": {"bn": "আমি বুঝেছি ও রাজি", "en": "I understand and agree"},
}

_REF_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


class TelegramLogin(BaseModel):
    init_data: str = Field(min_length=10, max_length=4096)
    device_id: str | None = Field(default=None, max_length=64)        # random id kept on the phone (one referral per phone)


class NoticeAck(BaseModel):
    version: str = Field(min_length=1, max_length=32)


def public_user(u: dict) -> dict:
    return {
        "uid": u["uid"], "player_id": u["player_id"], "username": u.get("username"),
        "first_name": u.get("first_name", ""), "photo_url": u.get("photo_url"),
        "language": u.get("language", "bn"), "referral_code": u["referral_code"],
        "notif_prefs": u.get("notif_prefs", {}),
        "status": u.get("status", "active"), "restricted": u.get("status", "active") != "active",
    }


def mask_name(name: str | None) -> str:
    """Shown to the inviter instead of the friend's full name."""
    name = (name or "Player").strip() or "Player"
    return name[0] + "•" * min(4, max(1, len(name) - 1))


def _new_referral_code(fs) -> str:
    for _ in range(8):
        code = "".join(secrets.choice(_REF_ALPHABET) for _ in range(8))
        if not list(fs.collection(db.USERS).where("referral_code", "==", code).limit(1).stream()):
            return code
    raise RuntimeError("could_not_allocate_referral_code")


def _find_referrer(fs, start_param: str | None, own_uid: int) -> int | None:
    if not start_param or not start_param.startswith("ref_"):
        return None
    code = start_param[4:].upper()
    if not (4 <= len(code) <= 16) or any(c not in _REF_ALPHABET for c in code):
        return None
    docs = list(fs.collection(db.USERS).where("referral_code", "==", code).limit(1).stream())
    if not docs:
        return None
    ref_uid = int(docs[0].id)
    return ref_uid if ref_uid != own_uid else None


def _create_user(fs, tg, start_param: str | None) -> dict:
    from firebase_admin import firestore

    player_no = db.next_sequence("player_id")
    user_ref = fs.collection(db.USERS).document(str(tg.id))
    contact = fs.collection(db.BOT_CONTACTS).document(str(tg.id)).get()
    contact = contact.to_dict() if contact.exists else {}
    referrer = _find_referrer(fs, start_param, tg.id)
    if referrer is None:                      # link came through the bot: /start ref_CODE
        pend = fs.collection(db.PENDING_REFERRALS).document(str(tg.id)).get()
        if pend.exists:
            referrer = _find_referrer(fs, "ref_" + str(pend.to_dict().get("code", "")), tg.id)
    data = {
        "uid": tg.id, "player_id": f"GA{100000 + player_no}", "username": tg.username,
        "first_name": tg.first_name, "last_name": tg.last_name, "photo_url": tg.photo_url,
        "language": "bn", "status": "active",
        "referral_code": _new_referral_code(fs),
        "referred_by": referrer,
        "bot_started": bool(contact.get("started")), "bot_blocked": bool(contact.get("blocked")),
        "notif_prefs": {"announcements": True, "tournaments": True, "support": True,
                        "wallet": True, "security": True},
        "signup_bonus_granted": False, "notice_ack_version": None,
        "created_at": firestore.SERVER_TIMESTAMP, "last_seen_at": firestore.SERVER_TIMESTAMP,
    }

    @firestore.transactional
    def _tx(tx):
        snap = user_ref.get(transaction=tx)
        if snap.exists:                      # created concurrently by a parallel login
            return snap.to_dict()
        tx.set(user_ref, data)
        wallet.create_wallet_tx(tx, tg.id)   # a user never exists without a wallet
        if data["referred_by"]:
            tx.set(fs.collection(db.REFERRALS).document(str(tg.id)), {
                "referrer_id": data["referred_by"], "referred_id": tg.id, "status": "pending",
                "flags": [], "reward_cents": 0, "display": mask_name(tg.first_name),
                "created_at": firestore.SERVER_TIMESTAMP})
        return data

    return _tx(fs.transaction())


def _grant_signup_bonus(fs, user: dict) -> None:
    """Idempotent: the fixed key means a retry can never credit twice."""
    amount = appconfig.signup_bonus_cents()
    if user.get("signup_bonus_granted") or amount <= 0:
        return
    wallet.apply_tx(user["uid"], "balance", amount, "signup_bonus",
                    key="signup_bonus_v1", note="Welcome bonus")
    fs.collection(db.USERS).document(str(user["uid"])).update({"signup_bonus_granted": True})
    user["signup_bonus_granted"] = True


@router.post("/telegram", dependencies=[Depends(rate_limit_ip("login", 30, 60))])
def telegram_login(body: TelegramLogin):
    try:
        tg = validate_init_data(body.init_data, settings.bot_token, settings.initdata_max_age_seconds)
    except InitDataError:
        raise HTTPException(401, "invalid_init_data") from None

    # start_param is covered by Telegram's signature, so it is trustworthy after validation.
    start_param = dict(parse_qsl(body.init_data)).get("start_param")

    fs = db.get_db()
    snap = fs.collection(db.USERS).document(str(tg.id)).get()
    is_new = not snap.exists
    if snap.exists:
        user = snap.to_dict()          # a banned player still gets in, but the app only offers Support
        changes = {}
        for field, value in (("first_name", tg.first_name), ("last_name", tg.last_name),
                             ("username", tg.username), ("photo_url", tg.photo_url)):
            if user.get(field) != value:
                changes[field] = value
        last_seen = user.get("last_seen_at")
        if changes or last_seen is None or time.time() - last_seen.timestamp() > 600:
            from firebase_admin import firestore
            changes["last_seen_at"] = firestore.SERVER_TIMESTAMP
            fs.collection(db.USERS).document(str(tg.id)).update(changes)
            user.update({k: v for k, v in changes.items() if k != "last_seen_at"})
            invalidate_user(tg.id)
    else:
        user = _create_user(fs, tg, start_param)
        staff_events.record("signup", f"নতুন প্লেয়ার {staff_events.who(user, tg.id)} অ্যাপে এসেছে", uid=tg.id, player_id=user.get("player_id"))

    if user.get("status", "active") == "active":
        _grant_signup_bonus(fs, user)
        try:
            referral.on_login(fs, user, body.device_id, is_new)
        except Exception:                                        # noqa: BLE001
            log.exception("Referral step failed for %s", tg.id)   # login must never fail because of it
    return {
        "token": create_player_token(tg.id),
        "user": public_user(user),
        "balances": wallet.get_balances(tg.id),
        "notice": NOTICE,
        "channel_url": _channel_url(),
    }


def _channel_url() -> str | None:
    """Public link of the team channel (CHANNEL_URL, or made from CHANNEL_ID=@name). Nothing secret."""
    import os

    url = os.environ.get("CHANNEL_URL", "").strip()
    if url.startswith("https://t.me/"):
        return url
    cid = settings.channel_id
    return f"https://t.me/{cid[1:]}" if cid.startswith("@") and len(cid) > 3 else None


@router.post("/notice-ack")
def notice_ack(body: NoticeAck, user: dict = Depends(rate_limit_user("notice", 20, 60))):
    """Records that this player accepted the rules (evidence for bans and reward decisions)."""
    if body.version != NOTICE["version"]:
        raise HTTPException(400, "stale_notice_version")
    from firebase_admin import firestore
    db.get_db().collection(db.USERS).document(str(user["uid"])).update(
        {"notice_ack_version": body.version, "notice_ack_at": firestore.SERVER_TIMESTAMP})
    return {"ok": True}


@router.get("/me")
def me(user: dict = Depends(rate_limit_user("me", 60, 60, allow_inactive=True))):
    return {"user": public_user(user), "balances": wallet.get_balances(user["uid"])}
