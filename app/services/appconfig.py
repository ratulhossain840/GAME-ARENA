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

# Rules shown on EVERY tournament (before the tournament's own rules). Management edits them in Settings.
TEXT_DEFAULTS = {
    "rules_bn": ("১. গেমে বোমা (গ্রেনেড) ব্যবহার করা যাবে না।\n২. AWM ব্যবহার করা যাবে না।\n"
                 "৩. হ্যাক, চিট বা তৃতীয় পক্ষের অ্যাপ ব্যবহার করলে আইডি ব্যান হবে ও পুরস্কার মিলবে না।\n"
                 "৪. ম্যাচ শেষ হওয়ার ২০ মিনিটের মধ্যে অ্যাপে কিল ও বুইয়ার স্ক্রিনশট জমা দিতে হবে। দেরিতে জমা নেওয়া হবে না।\n"
                 "৫. সঠিক Free Fire UID ও নাম দিতে হবে।"),
    "rules_en": ("1. No bombs (grenades) in the game.\n2. No AWM.\n"
                 "3. Hacks, cheats or third-party apps mean an ID ban and no reward.\n"
                 "4. Submit your kills and Booyah screenshot in the app within 20 minutes after the match ends. Late proofs are not accepted.\n"
                 "5. Enter your correct Free Fire UID and name."),
}
TEXT_DEFAULTS.update({
    "ludo_rules_bn": ("১. প্রতি ম্যাচে ৪ জন খেলবে। শুধু প্রথম স্থান অধিকারী পুরস্কার পাবেন, অন্য কেউ কিছু পাবেন না।\n"
                      "২. ম্যাচ শুরুর ৫ মিনিট আগে অ্যাপে রুম আইডি দেখা যাবে। পাসওয়ার্ড লাগবে না।\n"
                      "৩. শুধু যারা জয়েন করেছেন তারাই রুমে ঢুকবেন। বাইরের কাউকে খেলালে বা অন্যের হয়ে খেললে আইডি ব্যান হবে।\n"
                      "৪. হ্যাক, মোড বা চিটিং করলে আইডি ব্যান হবে ও পুরস্কার মিলবে না।\n"
                      "৫. ম্যাচ শেষ হওয়ার ২০ মিনিটের মধ্যে বিজয়ী অ্যাপে জয়ের স্কিনশট জমা দেবেন। দেরিতে জমা নেওয়া হবে না।\n"
                      "৬. ভুয়া বা অন্যের স্কিনশট জমা দিলে আইডি ব্যান হবে।"),
    "ludo_rules_en": ("1. 4 players per match. Only the first place wins a prize; nobody else gets anything.\n"
                      "2. The Room ID appears in the app 5 minutes before the start. No password is needed.\n"
                      "3. Only players who joined may enter the room. Letting outsiders play or playing for someone else means a ban.\n"
                      "4. Hacks, mods or cheating mean an ID ban and no prize.\n"
                      "5. The winner submits the winning screenshot in the app within 20 minutes after the match ends. Late proofs are not accepted.\n"
                      "6. Submitting a fake screenshot or someone else's screenshot means a ban."),
})
TEXT_MAX = 4000

_cache: tuple[float, dict] | None = None


def get() -> dict:
    global _cache
    if _cache and _cache[0] > time.monotonic():
        return _cache[1]
    snap = db.get_db().collection(db.SYSTEM_SETTINGS).document("app").get()
    val = (snap.to_dict() or {}).get("value", {}) if snap.exists else {}
    out = {k: _clean(k, val.get(k, d)) for k, d in DEFAULTS.items()}
    for k, d in TEXT_DEFAULTS.items():
        v = val.get(k)
        out[k] = v if isinstance(v, str) and v.strip() and len(v) <= TEXT_MAX else d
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
        if k in TEXT_DEFAULTS:
            if not isinstance(v, str) or not v.strip() or len(v) > TEXT_MAX:
                raise ValueError("invalid_setting")
            current[k] = v.strip()
            continue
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
    """Fixed in code (money.REFERRAL_REWARD_CENTS); no dashboard setting."""
    from app.core import money
    return money.REFERRAL_REWARD_CENTS


def default_rules(game: str = "freefire") -> dict:
    g = get()
    if game == "ludo":
        return {"bn": g["ludo_rules_bn"], "en": g["ludo_rules_en"]}
    return {"bn": g["rules_bn"], "en": g["rules_en"]}
