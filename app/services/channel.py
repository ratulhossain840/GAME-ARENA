# app/services/channel.py
"""Automatic posts to the team's public Telegram channel.

Anything worth announcing (new tournament, match started, Booyah winner, paid withdrawal, team
notice) is written to the `channel_posts` queue with a fixed key, so the same event can never be
posted twice. The bot's background worker sends queued posts, a few per cycle (Telegram allows about
20 posts a minute to one channel) and retries failures with a back-off.

Needs CHANNEL_ID (for example @mychannel or -1001234567890) and the bot added to that channel as an
administrator who can post. Without CHANNEL_ID everything here quietly does nothing.
Private data (bKash/Nagad numbers, wallet addresses, TrxIDs, passwords) is never put in a post.
"""
from __future__ import annotations

import html
import logging
from decimal import ROUND_HALF_UP, Decimal
from datetime import datetime, timedelta, timezone

from app import db
from app.config import settings
from app.core import money

log = logging.getLogger("game_arena.channel")

DHAKA = timezone(timedelta(hours=6))
MAX_ATTEMPTS = 6
BACKOFF_SECONDS = [30, 120, 600, 1800, 7200, 21600]
METHOD_NAMES = {"bkash": "bKash", "nagad": "Nagad", "usdt_bep20": "USDT (BEP20)", "usdt_erc20": "USDT (ERC20)"}
BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
BN_DAYS = ["সোমবার", "মঙ্গলবার", "বুধবার", "বৃহস্পতিবার", "শুক্রবার", "শনিবার", "রবিবার"]
BN_MONTHS = ["জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর", "নভেম্বর", "ডিসেম্বর"]
EN_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _bn(n) -> str:
    return str(n).translate(BN_DIGITS)


def bn_date(dt: datetime) -> str:
    d = dt.astimezone(DHAKA)
    return f"{BN_DAYS[d.weekday()]}, {_bn(d.day)} {BN_MONTHS[d.month - 1]} {_bn(d.year)}"


def bn_time(dt: datetime) -> str:
    d = dt.astimezone(DHAKA)
    h = d.hour
    part = "ভোর" if 4 <= h < 6 else "সকাল" if 6 <= h < 12 else "দুপুর" if 12 <= h < 15 else "বিকাল" if 15 <= h < 18 else "সন্ধ্যা" if 18 <= h < 20 else "রাত"
    h12 = h % 12 or 12
    return f"{part} {_bn(h12)}:{_bn(f'{d.minute:02d}')}"


def en_when(dt: datetime) -> str:
    d = dt.astimezone(DHAKA)
    return f"{EN_DAYS[d.weekday()]}, {d.day:02d} {d.strftime('%b %Y')}, {d.strftime('%I:%M %p')} (Bangladesh time)"


def usd_bdt(cents: int) -> str:
    return f"{money.format_usd(cents)} (৳{money.cents_to_bdt(cents):,.0f})"


def ludo_bdt(cents: int) -> str:
    """Ludo amounts are shown as whole taka: 77 cents -> ৳১০০, 231 cents -> ৳৩০০ (1 USD = 130 BDT)."""
    return f"৳{_bn(int(money.cents_to_bdt(cents).quantize(Decimal('1'), rounding=ROUND_HALF_UP)))}"


def ludo_bdt_en(cents: int) -> str:
    return f"৳{int(money.cents_to_bdt(cents).quantize(Decimal('1'), rounding=ROUND_HALF_UP))}"


def _e(x) -> str:
    return html.escape(str(x or "").strip())


# ───────────── text builders (pure, tested) ─────────────
def _ludo_details(t: dict) -> dict:
    fee, prize = int(t.get("entry_cents", 0)), int(t.get("booyah_cents") or t.get("prize_cents", 0))
    bn = [f"📅 তারিখ: {bn_date(t['starts_at'])}", f"⏰ সময়: {bn_time(t['starts_at'])} (বাংলাদেশ সময়)",
          "👥 প্লেয়ার: ম্যাচে ৪ জন", f"💵 জয়েন ফি: {ludo_bdt(fee)}" if fee else "💵 জয়েন ফি: ফ্রি",
          f"🏆 প্রথম স্থান: {ludo_bdt(prize)} (শুধু বিজয়ী পুরস্কার পাবেন)"]
    en = [f"📅 When: {en_when(t['starts_at'])}", "👥 Players: 4 per match",
          f"💵 Entry: {ludo_bdt_en(fee)}" if fee else "💵 Entry: Free",
          f"🏆 First place: {ludo_bdt_en(prize)} (only the winner is paid)"]
    return {"bn": bn, "en": en}


def tournament_details(t: dict) -> dict:
    """Bangla and English lines that describe a tournament, used by the channel post AND the player notice."""
    if t.get("game_id") == "ludo":
        return _ludo_details(t)
    fee = int(t.get("entry_cents", 0))
    free = fee == 0
    bn = [f"📅 তারিখ: {bn_date(t['starts_at'])}", f"⏰ সময়: {bn_time(t['starts_at'])} (বাংলাদেশ সময়)",
          f"👥 প্লেয়ার: প্রতি রুমে {_bn(t['player_count'])} জন",
          "💵 জয়েন ফি: ফ্রি" if free else f"💵 জয়েন ফি: {usd_bdt(fee)}"]
    en = [f"📅 When: {en_when(t['starts_at'])}", f"👥 Players: {t['player_count']} per room",
          "💵 Entry: Free" if free else f"💵 Entry: {money.format_usd(fee)}"]
    if int(t.get("prize_cents", 0)) > 0:
        bn.append(f"🏆 মোট পুরস্কার: {usd_bdt(int(t['prize_cents']))}")
        en.append(f"🏆 Prize pool: {money.format_usd(int(t['prize_cents']))}")
    if int(t.get("kill_cents", 0)) > 0:
        bn.append(f"🎯 প্রতি কিলে: {usd_bdt(int(t['kill_cents']))}")
        en.append(f"🎯 Per kill: {money.format_usd(int(t['kill_cents']))}")
    elif free:
        bn.append("🎯 কিলের জন্য টাকা নেই, শুধু বুইয়ায় পুরস্কার")
        en.append("🎯 No reward per kill, only for Booyah")
    if int(t.get("booyah_cents", 0)) > 0:
        bn.append(f"👑 বুইয়া পুরস্কার: {usd_bdt(int(t['booyah_cents']))}")
        en.append(f"👑 Booyah reward: {money.format_usd(int(t['booyah_cents']))}")
    return {"bn": bn, "en": en}


def new_tournament_post(t: dict) -> str:
    lines = tournament_details(t)["bn"]
    if t.get("game_id") == "ludo":
        return (f"🎲 <b>নতুন লুডু কিং ম্যাচ!</b>\n\n🎮 <b>{_e(t['title_bn'])}</b>\n\n" + "\n".join(lines) +
                "\n\n🔐 রুম আইডি ম্যাচ শুরুর ৫ মিনিট আগে অ্যাপে দেখা যাবে, পাসওয়ার্ড লাগে না।"
                "\n👇 নিচের বোতাম চেপে অ্যাপ খুলে এখনই জয়েন করুন।")
    return (f"🔥 <b>নতুন টুর্নামেন্ট!</b>\n\n🎮 <b>{_e(t['title_bn'])}</b>\n\n" + "\n".join(lines) +
            "\n\n🔐 রুম আইডি ও পাসওয়ার্ড ম্যাচ শুরুর ১৫ মিনিট আগে অ্যাপে দেখা যাবে।"
            "\n👇 নিচের বোতাম চেপে অ্যাপ খুলে এখনই জয়েন করুন।")


def match_live_post(t: dict, joined: int) -> str:
    return (f"🚦 <b>ম্যাচ শুরু হয়েছে!</b>\n\n🎮 <b>{_e(t['title_bn'])}</b>\n👥 জয়েন করেছেন: {_bn(joined)} জন\n\n"
            "যারা জয়েন করেছেন, অ্যাপ খুলে রুমের তথ্য দেখে ঢুকে পড়ুন। শুভকামনা! 🍀")


def winner_post(t: dict, name: str, entry_cents: int, kills: int, reward_cents: int) -> str:
    fee = "ফ্রি" if entry_cents == 0 else usd_bdt(entry_cents)
    return (f"🏆 <b>বুইয়া বিজয়ী!</b> 👑\n\n🎮 {_e(t['title_bn'])}\n👤 বিজয়ী: <b>{_e(name)}</b>\n"
            f"💵 এন্ট্রি ফি দিয়েছেন: {fee}\n🎯 কিল: {_bn(kills)}\n💰 পুরস্কার পেয়েছেন: <b>{usd_bdt(reward_cents)}</b>\n\n"
            "অভিনন্দন! 🎉 পরের ম্যাচে আপনিও জিততে পারেন।")


def ludo_winner_post(t: dict, name: str, entry_cents: int, reward_cents: int) -> str:
    fee = "ফ্রি" if entry_cents == 0 else ludo_bdt(entry_cents)
    return (f"🏆 <b>লুডু কিং বিজয়ী!</b> 🎲\n\n🎮 {_e(t['title_bn'])}\n👤 বিজয়ী: <b>{_e(name)}</b>\n"
            f"💵 জয়েন ফি দিয়েছেন: {fee}\n💰 পুরস্কার পেয়েছেন: <b>{ludo_bdt(reward_cents)}</b>\n\n"
            "অভিনন্দন! 🎉 পরের ম্যাচে আপনিও জিততে পারেন।")


def ludo_batch_text(t: dict, count: int, last_start: datetime) -> tuple[str, str]:
    """One notice for a whole batch of Ludo matches (for players inside the app and bot)."""
    fee, prize = int(t.get("entry_cents", 0)), int(t.get("prize_cents", 0))
    bn = (f"আজকের লুডু কিং ম্যাচ প্রস্তুত! মোট {_bn(count)}টি ম্যাচ।\n\n"
          f"📅 {bn_date(t['starts_at'])}\n⏰ প্রথম ম্যাচ: {bn_time(t['starts_at'])}, শেষ ম্যাচ: {bn_time(last_start)}\n"
          f"👥 প্রতি ম্যাচে ৪ জন\n💵 জয়েন ফি: {ludo_bdt(fee)}\n🏆 প্রথম স্থান: {ludo_bdt(prize)} (শুধু বিজয়ী পুরস্কার পাবেন)\n\n"
          "🔐 রুম আইডি ম্যাচ শুরুর ৫ মিনিট আগে অ্যাপে দেখা যাবে, পাসওয়ার্ড লাগে না। অ্যাপ খুলে পছন্দের ম্যাচে জয়েন করুন।")
    en = (f"Today's Ludo King matches are ready! {count} matches in total.\n\n"
          f"📅 {en_when(t['starts_at'])}\n⏰ Last match: {last_start.astimezone(DHAKA).strftime('%I:%M %p')}\n"
          f"👥 4 players per match\n💵 Entry: {ludo_bdt_en(fee)}\n🏆 First place: {ludo_bdt_en(prize)} (only the winner is paid)\n\n"
          "🔐 The Room ID appears in the app 5 minutes before each match (no password). Open the app and join a match.")
    return bn, en


def ludo_batch_post(t: dict, count: int, last_start: datetime) -> str:
    fee, prize = int(t.get("entry_cents", 0)), int(t.get("prize_cents", 0))
    return (f"🎲 <b>লুডু কিং ম্যাচ প্রস্তুত!</b>\n\nমোট <b>{_bn(count)}টি</b> ম্যাচ\n📅 {bn_date(t['starts_at'])}\n"
            f"⏰ প্রথম ম্যাচ: {bn_time(t['starts_at'])} · শেষ ম্যাচ: {bn_time(last_start)}\n👥 প্রতি ম্যাচে ৪ জন\n"
            f"💵 জয়েন ফি: {ludo_bdt(fee)}\n🏆 প্রথম স্থান: {ludo_bdt(prize)} (শুধু বিজয়ী পুরস্কার পাবেন)\n\n"
            "🔐 রুম আইডি ম্যাচ শুরুর ৫ মিনিট আগে অ্যাপে দেখা যাবে, পাসওয়ার্ড লাগে না।\n👇 নিচের বোতাম চেপে অ্যাপ খুলে জয়েন করুন।")


def withdraw_post(name: str, player_id: str, cents: int, method: str) -> str:
    return (f"💸 <b>উইথড্র পেমেন্ট সম্পন্ন!</b> ✅\n\n👤 {_e(name)} ({_e(player_id)})\n💰 পরিমাণ: <b>{usd_bdt(cents)}</b>\n"
            f"🏦 মাধ্যম: {_e(METHOD_NAMES.get(method, method))}\n\nটাকা জিতুন, সহজে তুলুন — GAME ARENA।")


def announcement_post(title: str, body: str) -> str:
    return f"📢 <b>{_e(title)}</b>\n\n{_e(body)}"[:3900]


# ───────────── queue ─────────────
def enabled() -> bool:
    return bool(settings.channel_id)


def enqueue(key: str, text: str) -> bool:
    """Queues one post. The key makes it idempotent. Never raises: a channel problem must not break payments."""
    if not enabled():
        return False
    try:
        from firebase_admin import firestore
        from google.api_core.exceptions import AlreadyExists

        try:
            db.get_db().collection(db.CHANNEL_POSTS).document(key).create({
                "text": text[:4000], "status": "queued", "attempts": 0, "last_error": None,
                "next_attempt_at": datetime.now(timezone.utc), "created_at": firestore.SERVER_TIMESTAMP})
        except AlreadyExists:
            return False
        return True
    except Exception:                                            # noqa: BLE001
        log.exception("Could not queue channel post %s", key)
        return False


def deliver_due(send, limit: int = 4) -> dict:
    """`send(chat_id, text)` is given by the bot. A few posts per cycle keeps us under Telegram's channel limit."""
    from firebase_admin import firestore

    counts = {"sent": 0, "retry": 0, "failed": 0}
    if not enabled():
        return counts
    fs = db.get_db()
    now = datetime.now(timezone.utc)
    due = []
    for d in fs.collection(db.CHANNEL_POSTS).where("status", "==", "queued").limit(100).stream():
        na = (d.to_dict() or {}).get("next_attempt_at")
        if na is None or na <= now:
            due.append(d)
    due.sort(key=lambda d: d.to_dict().get("created_at") or now)
    for d in due[:limit]:
        p = d.to_dict()
        attempts = p.get("attempts", 0) + 1
        try:
            send(settings.channel_id, p["text"])
            d.reference.update({"status": "sent", "attempts": attempts, "last_error": None, "sent_at": firestore.SERVER_TIMESTAMP})
            counts["sent"] += 1
        except Exception as exc:                                  # noqa: BLE001
            msg = f"{type(exc).__name__}: {str(exc)[:160]}"
            log.warning("Channel post %s failed (%s). Is the bot an admin of the channel and CHANNEL_ID correct?", d.id, msg)
            if attempts >= MAX_ATTEMPTS:
                d.reference.update({"status": "failed", "attempts": attempts, "last_error": msg})
                counts["failed"] += 1
            else:
                d.reference.update({"attempts": attempts, "last_error": msg,
                                    "next_attempt_at": now + timedelta(seconds=BACKOFF_SECONDS[min(attempts - 1, 5)])})
                counts["retry"] += 1
    return counts
