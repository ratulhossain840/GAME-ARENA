# app/services/staff_events.py
"""Activity feed for the team: who deposited, who asked to withdraw, who joined a match, new proofs,
new support messages. It feeds three things:

  1. the staff Home dashboard (counters, today's numbers, a recent-activity list),
  2. the red badges in the staff menu,
  3. the Admin bot, which pushes the same events to the team's Telegram.

`record()` never raises: a failure here must not break a deposit or a join.
Firestore cost: one event write + one counter write per event; the dashboard is cached for 45 s;
the bot worker looks for undelivered events only when at least one recipient is configured.
Events never contain a bKash/Nagad number, a wallet address, a TrxID or a password.
"""
from __future__ import annotations

import html
import logging
import os
import time
from datetime import datetime, timedelta, timezone

from app import db

log = logging.getLogger("game_arena.staff_events")

DHAKA = timezone(timedelta(hours=6))
STALE_PUSH_SECONDS = 30 * 60          # never push an event older than this (e.g. after a long sleep or first setup)
CACHE_SECONDS = 45
RECIPIENT_CACHE_SECONDS = 300

# kind -> (emoji, bangla label, permission needed to see/receive it, staff-panel page, push to the bot?)
KINDS: dict[str, tuple[str, str, str, str, bool]] = {
    "signup":           ("👤", "নতুন প্লেয়ার",       "users.read",       "players",     True),
    "deposit_request":  ("💰", "নতুন ডিপোজিট",       "payments.review",  "payments",    True),
    "deposit_approved": ("✅", "ডিপোজিট অ্যাপ্রুভ",    "payments.review",  "payments",    False),
    "withdraw_request": ("🏧", "উইথড্র অনুরোধ",       "payments.review",  "payments",    True),
    "withdraw_paid":    ("💸", "উইথড্র পেইড",         "payments.review",  "payments",    False),
    "join":             ("🎮", "ম্যাচে জয়েন",         "tournaments.read", "tournaments", True),
    "proof":            ("📸", "রেজাল্ট প্রুফ",        "proofs.review",    "proofs",      True),
    "ticket":           ("🆘", "সাপোর্ট মেসেজ",       "tickets.read",     "support",     True),
    "ban":              ("🚫", "ব্যান / আনব্যান",      "users.read",       "players",     False),
    "match_soon":       ("⏰", "ম্যাচ শুরু হবে",       "tournaments.read", "tournaments", True),
}
COALESCE = ("join", "signup")         # many in one tick -> one Telegram message


class Cache:
    dash: tuple[float, dict] | None = None
    recipients: tuple[float, list] | None = None


def _day_key(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(DHAKA).strftime("%Y-%m-%d")


def who(user: dict | None, uid=None) -> str:
    """'Name (GA123456)' for a feed line."""
    user = user or {}
    name = (user.get("first_name") or user.get("username") or "Player").strip()[:30]
    pid = user.get("player_id") or (f"#{uid}" if uid else "")
    return f"{name} ({pid})" if pid else name


def who_uid(uid: int) -> str:
    try:
        snap = db.get_db().collection(db.USERS).document(str(uid)).get()
        return who(snap.to_dict() if snap.exists else None, uid)
    except Exception:                                            # noqa: BLE001
        return f"#{uid}"


def record(kind: str, text_bn: str, *, uid: int | None = None, player_id: str | None = None,
           ref: str | None = None, cents: int = 0, page: str | None = None) -> None:
    """Adds one event and bumps today's counters. Never raises."""
    if kind not in KINDS:
        return
    try:
        from firebase_admin import firestore

        fs = db.get_db()
        now = datetime.now(timezone.utc)
        fs.collection(db.STAFF_EVENTS).add({
            "kind": kind, "text_bn": text_bn[:300], "uid": uid, "player_id": player_id, "ref": ref,
            "cents": int(cents or 0), "page": page, "created_at": now, "delivered": False})
        upd = {f"{kind}_n": firestore.Increment(1)}
        if cents:
            upd[f"{kind}_cents"] = firestore.Increment(int(cents))
        fs.collection(db.STAFF_STATS).document(_day_key(now)).set(upd, merge=True)
        Cache.dash = None                                        # next dashboard call is fresh
    except Exception:                                            # noqa: BLE001
        log.exception("staff event %s could not be recorded", kind)


# ───────────── reading ─────────────
def _iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else None


def public_event(eid: str, d: dict) -> dict:
    emoji, label, _perm, page, _push = KINDS.get(d.get("kind"), ("•", "ঘটনা", "overview.read", "home", False))
    return {"id": eid, "kind": d.get("kind"), "emoji": emoji, "label": label, "text": d.get("text_bn", ""),
            "uid": d.get("uid"), "player_id": d.get("player_id"), "ref": d.get("ref"),
            "cents": d.get("cents", 0), "page": d.get("page") or page, "at": _iso(d.get("created_at"))}


def recent(limit: int = 30) -> list[dict]:
    from firebase_admin import firestore

    q = (db.get_db().collection(db.STAFF_EVENTS)
         .order_by("created_at", direction=firestore.Query.DESCENDING).limit(max(1, min(limit, 100))))
    return [public_event(s.id, s.to_dict()) for s in q.stream()]


def _count(q) -> int:
    return q.count().get()[0][0].value


def counts() -> dict:
    fs = db.get_db()
    return {
        "pending_deposits": _count(fs.collection(db.DEPOSITS).where("status", "==", "pending")),
        "pending_withdrawals": _count(fs.collection(db.WITHDRAWALS).where("status", "==", "pending")),
        "pending_proofs": _count(fs.collection(db.MATCH_PROOFS).where("status", "==", "pending")),
        "open_tickets": _count(fs.collection(db.SUPPORT_TICKETS).where("status", "==", "open")),
        "upcoming_tournaments": _count(fs.collection(db.TOURNAMENTS).where("status", "==", "upcoming")),
        "live_tournaments": _count(fs.collection(db.TOURNAMENTS).where("status", "==", "live")),
        "users": _count(fs.collection(db.USERS)),
        "banned": _count(fs.collection(db.USERS).where("status", "==", "banned")),
    }


def today() -> dict:
    snap = db.get_db().collection(db.STAFF_STATS).document(_day_key()).get()
    d = snap.to_dict() if snap.exists else {}
    g = lambda k: int(d.get(k, 0) or 0)                          # noqa: E731
    return {"signups": g("signup_n"), "deposit_requests": g("deposit_request_n"),
            "deposits_approved": g("deposit_approved_n"), "deposits_approved_cents": g("deposit_approved_cents"),
            "withdraw_requests": g("withdraw_request_n"), "withdrawals_paid": g("withdraw_paid_n"),
            "withdrawals_paid_cents": g("withdraw_paid_cents"), "joins": g("join_n"),
            "proofs": g("proof_n"), "tickets": g("ticket_n")}


def soon_matches(minutes: int = 90) -> list[dict]:
    """Upcoming matches starting within the next hour and a half, so the team sees what is next."""
    now = datetime.now(timezone.utc)
    q = (db.get_db().collection(db.TOURNAMENTS).where("starts_at", ">", now - timedelta(minutes=30))
         .where("starts_at", "<=", now + timedelta(minutes=minutes)).limit(30))
    out = []
    for s in q.stream():
        d = s.to_dict()
        if d.get("status") not in ("upcoming", "live"):
            continue
        game = d.get("game_id", "freefire")
        out.append({"id": s.id, "game_id": game, "title": d.get("title_bn", s.id), "status": d["status"],
                    "starts_at": _iso(d["starts_at"]), "joined": int(d.get("joined_count", 0)),
                    "capacity": int(d.get("player_count", 0)) * int(d.get("max_rooms", 1)) if game != "ludo" else int(d.get("player_count", 4)),
                    "page": f"{game}/{s.id}"})
    out.sort(key=lambda r: r["starts_at"])
    return out[:12]


def dashboard(force: bool = False) -> dict:
    if not force and Cache.dash and Cache.dash[0] > time.monotonic():
        return Cache.dash[1]
    out = {"counts": counts(), "today": today(), "events": recent(30), "soon": soon_matches(),
           "generated_at": datetime.now(timezone.utc).isoformat()}
    Cache.dash = (time.monotonic() + CACHE_SECONDS, out)
    return out


# ───────────── Admin bot delivery ─────────────
def owner_ids() -> list[int]:
    out = []
    for part in os.environ.get("ADMIN_TELEGRAM_IDS", "").replace(";", ",").split(","):
        part = part.strip()
        if part.isdigit():
            out.append(int(part))
    return out


def _recipients() -> list[tuple[int, str]]:
    """[(telegram_id, role)] — owners from the environment (full access) plus staff accounts that have a telegram_id."""
    if Cache.recipients and Cache.recipients[0] > time.monotonic():
        return Cache.recipients[1]
    people = {i: "management" for i in owner_ids()}
    try:
        for s in db.get_db().collection(db.STAFF_ACCOUNTS).limit(200).stream():
            d = s.to_dict()
            tg = d.get("telegram_id")
            if d.get("is_active", True) and isinstance(tg, int):
                people.setdefault(tg, d["role"])
    except Exception:                                            # noqa: BLE001
        log.exception("could not load staff Telegram ids")
    out = list(people.items())
    Cache.recipients = (time.monotonic() + RECIPIENT_CACHE_SECONDS, out)
    return out


def format_push(kind: str, text: str) -> str:
    emoji, label, *_ = KINDS[kind]
    return f"{emoji} <b>{label}</b>\n{html.escape(text)}"


def format_group(kind: str, texts: list[str]) -> str:
    emoji, label, *_ = KINDS[kind]
    shown = "\n".join("• " + html.escape(t) for t in texts[:15])
    more = f"\n… আরও {len(texts) - 15} জন" if len(texts) > 15 else ""
    return f"{emoji} <b>{label} ({len(texts)})</b>\n{shown}{more}"


def deliver_due(send, limit: int = 60) -> dict:
    """`send(telegram_id, text, page)` is supplied by the Admin bot. Returns counts for logging."""
    from app.services import staff as staffsvc               # lazy: staff imports tournaments, which imports this module

    counts_ = {"events": 0, "messages": 0, "errors": 0}
    people = _recipients()
    if not people:
        return counts_
    fs = db.get_db()
    now = datetime.now(timezone.utc)
    rows = []
    for s in fs.collection(db.STAFF_EVENTS).where("delivered", "==", False).limit(limit).stream():
        rows.append((s, s.to_dict()))
    rows.sort(key=lambda r: r[1].get("created_at") or now)
    groups: dict[str, list[str]] = {}
    singles = []
    for snap, d in rows:
        kind = d.get("kind")
        age = (now - d["created_at"]).total_seconds() if d.get("created_at") else 0
        if kind in KINDS and KINDS[kind][4] and age <= STALE_PUSH_SECONDS:
            (groups.setdefault(kind, []).append(d.get("text_bn", "")) if kind in COALESCE else singles.append((kind, d)))
    msgs: list[tuple[str, str, str]] = []                        # (kind, text, page)
    for kind, d in singles:
        msgs.append((kind, format_push(kind, d.get("text_bn", "")), d.get("page") or KINDS[kind][3]))
    for kind, texts in groups.items():
        msgs.append((kind, format_push(kind, texts[0]) if len(texts) == 1 else format_group(kind, texts), KINDS[kind][3]))
    for kind, text, page in msgs:
        perm = KINDS[kind][2]
        for tg_id, role in people:
            if not staffsvc.has_permission(role, perm):
                continue
            try:
                send(tg_id, text, page)
                counts_["messages"] += 1
            except Exception:                                    # noqa: BLE001
                counts_["errors"] += 1
                log.warning("admin bot send failed for %s", tg_id)
    for snap, _d in rows:
        try:
            snap.reference.update({"delivered": True})
            counts_["events"] += 1
        except Exception:                                        # noqa: BLE001
            log.exception("could not mark event delivered")
    return counts_
