# app/services/appconfig.py
"""Settings that management can change from the team dashboard (stored in system_settings/app).
Every money value is in USD cents. The USD/BDT rate is NOT here: it is fixed in app/core/money.py."""
from __future__ import annotations

import time

from app import db
from app.core import money

DEFAULTS = {
    "signup_bonus_cents": 0,        # given once to a new account; 0 = off
    "referral_reward_cents": 0,     # paid to the inviter when a referral qualifies; 0 = off
}
LIMITS = {"signup_bonus_cents": 100_000, "referral_reward_cents": 100_000}     # up to $1,000

_cache: tuple[float, dict] | None = None


def get() -> dict:
    global _cache
    if _cache and _cache[0] > time.monotonic():
        return _cache[1]
    snap = db.get_db().collection(db.SYSTEM_SETTINGS).document("app").get()
    val = (snap.to_dict() or {}).get("value", {}) if snap.exists else {}
    out = {k: _clean(k, val.get(k, d)) for k, d in DEFAULTS.items()}
    _cache = (time.monotonic() + 30, out)
    return out


def _clean(key: str, v) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= LIMITS[key]:
        return DEFAULTS[key]
    return v


def update(changes: dict, staff_id: str) -> dict:
    global _cache
    from firebase_admin import firestore

    current = dict(get())
    for k, v in changes.items():
        if k not in DEFAULTS or isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= LIMITS[k]:
            raise ValueError("invalid_setting")
        current[k] = v
    db.get_db().collection(db.SYSTEM_SETTINGS).document("app").set(
        {"value": current, "updated_by": staff_id, "updated_at": firestore.SERVER_TIMESTAMP})
    _cache = None
    return current


def signup_bonus_cents() -> int:
    return get()["signup_bonus_cents"]


def referral_reward_cents() -> int:
    return get()["referral_reward_cents"]
