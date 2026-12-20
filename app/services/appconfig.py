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
    "rules_bn": ("## সাধারণ নিয়ম\n"
                 "১. চিটিং করা যাবে না। অন্য কারও হয়ে খেলা বা অন্যকে দিয়ে খেলানো নিষেধ।\n"
                 "২. হ্যাক, মোড, স্ক্রিপ্ট বা তৃতীয় পক্ষের কোনো অ্যাপ ব্যবহার করা যাবে না। ধরা পড়লে আইডি ব্যান হবে ও পুরস্কার মিলবে না।\n"
                 "৩. অন্য প্লেয়ারের সাথে আগে থেকে মিলে খেলা (টিমিং) বা ফল ঠিক করে নেওয়া যাবে না।\n"
                 "৪. নিজের সঠিক Free Fire UID ও গেমের নাম দিয়ে জয়েন করতে হবে। ভুল UID দিলে পুরস্কার পাওয়া যাবে না।\n"
                 "৫. রুম আইডি ও পাসওয়ার্ড কাউকে দেওয়া যাবে না। জয়েন করা প্লেয়ার ছাড়া অন্য কেউ রুমে ঢুকলে সংশ্লিষ্ট আইডি ব্যান হবে।\n"
                 "৬. ম্যাচ শুরুর আগে রুমে ঢুকতে হবে। দেরিতে ঢুকলে বা ম্যাচ মিস করলে জয়েন ফি ফেরত হবে না।\n"
                 "## রেজাল্ট প্রুফ জমা দেওয়ার নিয়ম\n"
                 "৭. ম্যাচ শেষ হওয়ার ২০ মিনিটের মধ্যে অ্যাপে রেজাল্টের স্ক্রিনশট জমা দিতে হবে। দেরিতে জমা নেওয়া হবে না।\n"
                 "৮. স্ক্রিনশটে আপনার গেমের নাম, কিল সংখ্যা ও ফলাফল পরিষ্কার দেখা যেতে হবে। ঝাপসা বা কাটা স্ক্রিনশট বাতিল হতে পারে।\n"
                 "৯. এডিট করা, ভুয়া বা অন্যের স্ক্রিনশট দিলে আইডি ব্যান হবে ও পুরস্কার বাতিল হবে।\n"
                 "১০. একই স্ক্রিনশট একবারের বেশি জমা দেওয়া যাবে না।\n"
                 "১১. টিম প্রতিটি প্রুফ যাচাই করে পুরস্কার দেবে। টিমের সিদ্ধান্তই চূড়ান্ত।\n"
                 "## ফ্রি টুর্নামেন্ট\n"
                 "১২. ফ্রি টুর্নামেন্টে (যেমন শুক্রবারের ফ্রি ম্যাচ) শুধু তারাই খেলতে পারবে যারা অন্তত একবার টাকা দিয়ে কোনো ম্যাচে জয়েন করেছে। যারা কখনো টাকা দিয়ে জয়েন করেনি তারা ফ্রি টুর্নামেন্টে জয়েন করতে পারবে না।"),
    "rules_en": ("## General rules\n"
                 "1. No cheating. Playing for someone else, or letting someone else play for you, is not allowed.\n"
                 "2. No hacks, mods, scripts or third-party apps. If caught: ID ban and no reward.\n"
                 "3. No teaming up with other players and no fixing the result in advance.\n"
                 "4. Join with your own correct Free Fire UID and in-game name. A wrong UID means no reward.\n"
                 "5. Do not share the Room ID or password. If anyone who did not join enters the room, the related ID is banned.\n"
                 "6. Enter the room before the match starts. If you are late or miss the match, the entry fee is not refunded.\n"
                 "## How to submit your result proof\n"
                 "7. Submit your result screenshot in the app within 20 minutes after the match ends. Late proofs are not accepted.\n"
                 "8. The screenshot must clearly show your in-game name, kills and result. Blurry or cropped screenshots may be rejected.\n"
                 "9. An edited, fake or someone else's screenshot means an ID ban and the reward is cancelled.\n"
                 "10. The same screenshot cannot be submitted more than once.\n"
                 "11. The team checks every proof before paying. The team's decision is final.\n"
                 "## Free tournaments\n"
                 "12. Free tournaments (for example the Friday free match) are only for players who have joined at least one match with a paid entry before. Players who never paid to join a match cannot join a free tournament."),
}
TEXT_DEFAULTS.update({
    "ludo_rules_bn": ("১. প্রতি ম্যাচে ৪ জন খেলবে। শুধু প্রথম স্থান অধিকারী পুরস্কার পাবেন, অন্য কেউ কিছু পাবেন না।\n"
                      "২. ম্যাচ শুরুর ৫ মিনিট আগে অ্যাপে রুম আইডি দেখা যাবে। পাসওয়ার্ড লাগবে না।\n"
                      "৩. শুধু যারা জয়েন করেছেন তারাই রুমে ঢুকবেন। বাইরের কাউকে খেলালে বা অন্যের হয়ে খেললে আইডি ব্যান হবে।\n"
                      "৪. হ্যাক, মোড বা চিটিং করলে আইডি ব্যান হবে ও পুরস্কার মিলবে না।\n"
                      "৫. জয়েনের সময় আপনার Ludo King প্রোফাইলের নাম (বা আইডি) যা লিখেছেন, গেমে ঠিক সেই নামেই খেলতে হবে।\n"
                      "৬. ম্যাচ শেষ হওয়ার ২০ মিনিটের মধ্যে বিজয়ী অ্যাপে জয়ের স্কিনশট জমা দেবেন। স্কিনশটে বিজয়ীর নাম পরিষ্কার দেখা যেতে হবে এবং তা জয়েনের সময় দেওয়া নামের সাথে মিলতে হবে। দেরিতে জমা নেওয়া হবে না।\n"
                      "৭. ভুয়া, এডিট করা বা অন্যের স্কিনশট জমা দিলে আইডি ব্যান হবে ও পুরস্কার বাতিল হবে।\n"
                      "৮. টিমের সিদ্ধান্তই চূড়ান্ত।"),
    "ludo_rules_en": ("1. 4 players per match. Only the first place wins a prize; nobody else gets anything.\n"
                      "2. The Room ID appears in the app 5 minutes before the start. No password is needed.\n"
                      "3. Only players who joined may enter the room. Letting outsiders play or playing for someone else means a ban.\n"
                      "4. Hacks, mods or cheating mean an ID ban and no prize.\n"
                      "5. Play in the game with exactly the Ludo King profile name (or ID) you typed when you joined.\n"
                      "6. The winner submits the winning screenshot in the app within 20 minutes after the match ends. The winner's name must be clearly visible and must match the name given at joining. Late proofs are not accepted.\n"
                      "7. A fake, edited or someone else's screenshot means a ban and the prize is cancelled.\n"
                      "8. The team's decision is final."),
})
TEXT_MAX = 4000
# The old default text forbade AWM and grenades. That rule is gone, so a saved copy containing it is replaced by the new default.
LEGACY_FF_MARKERS = ("AWM", "গ্রেনেড", "grenade", "বোমা", "bomb")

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
        ok = isinstance(v, str) and v.strip() and len(v) <= TEXT_MAX
        if ok and k in ("rules_bn", "rules_en") and any(m in v for m in LEGACY_FF_MARKERS):
            ok = False                         # an older saved copy that still bans AWM/grenades: use the new default
        out[k] = v if ok else d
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
