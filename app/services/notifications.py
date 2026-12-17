# app/services/notifications.py
"""Central notification service.

notify() writes the in-app notification and queues a Telegram delivery. A background worker
(started by the bot in the next batch) calls deliver_due() to send queued messages, retry
failures with exponential backoff and mark blocked bots, so delivery works even when the
Mini App is closed. Every attempt is recorded in notification_logs.
"""
from __future__ import annotations

import html
import logging
from datetime import datetime, timedelta, timezone

from app import db

log = logging.getLogger("game_arena.notifications")

CATEGORIES = {"announcement", "bonus", "tournament", "match", "support", "account", "wallet"}
# Which preference switch controls which category. Security/account alerts cannot be switched off.
PREF_FOR_CATEGORY = {
    "announcement": "announcements", "bonus": "announcements",
    "tournament": "tournaments", "match": "tournaments",
    "support": "support", "wallet": "wallet", "account": "security",
}
MAX_ATTEMPTS = 6
BACKOFF_SECONDS = [30, 120, 600, 1800, 7200, 21600]


def telegram_allowed(prefs: dict | None, category: str) -> bool:
    if category == "account":
        return True
    key = PREF_FOR_CATEGORY.get(category, "announcements")
    return bool((prefs or {}).get(key, True))


def next_attempt_delay(attempts_done: int) -> int | None:
    """Seconds to wait before the next try, or None when retries are exhausted."""
    if attempts_done >= MAX_ATTEMPTS:
        return None
    return BACKOFF_SECONDS[min(attempts_done, len(BACKOFF_SECONDS) - 1)]


def format_telegram_text(lang: str, title: dict, body: dict) -> str:
    """Telegram HTML parse mode; all dynamic text is escaped so staff text cannot inject markup."""
    lang = lang if lang in ("bn", "en") else "bn"
    t = html.escape((title.get(lang) or title.get("en") or "").strip())
    b = html.escape((body.get(lang) or body.get("en") or "").strip())
    return f"<b>{t}</b>\n\n{b}"[:4000]


def notify(uid: int, category: str, title_bn: str, title_en: str, body_bn: str, body_en: str,
           link: str | None = None, force_telegram: bool = False, user: dict | None = None) -> str | None:
    """Creates the in-app notification and queues Telegram delivery. Returns the notification id."""
    if category not in CATEGORIES:
        raise ValueError("bad_category")
    from firebase_admin import firestore

    fs = db.get_db()
    if user is None:                       # broadcasts pass the user in to save a read per recipient
        user_snap = fs.collection(db.USERS).document(str(uid)).get()
        if not user_snap.exists:
            return None
        user = user_snap.to_dict()

    ref = fs.collection(db.NOTIFICATIONS).document()
    ref.set({
        "uid": uid, "category": category, "title_bn": title_bn, "title_en": title_en,
        "body_bn": body_bn, "body_en": body_en, "link": link, "is_read": False,
        "created_at": firestore.SERVER_TIMESTAMP,
    })

    if not telegram_allowed(user.get("notif_prefs"), category) and not force_telegram:
        status, err = "skipped", "preference_off"
    elif user.get("bot_blocked"):
        status, err = "blocked", "bot_blocked_by_user"
    elif not user.get("bot_started"):
        status, err = "skipped", "bot_not_started"
    else:
        status, err = "queued", None
    fs.collection(db.NOTIFICATION_LOGS).document(ref.id).set({
        "notification_id": ref.id, "uid": uid, "channel": "telegram", "status": status,
        "attempts": 0, "next_attempt_at": datetime.now(timezone.utc), "last_error": err,
        "created_at": firestore.SERVER_TIMESTAMP,
    })
    return ref.id


def broadcast(category: str, title_bn: str, title_en: str, body_bn: str, body_en: str,
              link: str | None = None, limit: int = 2000) -> int:
    """Sends one notice to every active player (in-app + Telegram). Runs in a background thread."""
    fs = db.get_db()
    done, last = 0, None
    try:
        while done < limit:
            q = fs.collection(db.USERS).where("status", "==", "active").limit(200)
            if last is not None:
                q = q.start_after(last)
            snaps = list(q.stream())
            if not snaps:
                break
            for s in snaps:
                if done >= limit:
                    break
                try:
                    notify(int(s.id), category, title_bn, title_en, body_bn, body_en, link=link, user=s.to_dict())
                    done += 1
                except Exception:                                  # noqa: BLE001
                    log.exception("Broadcast: could not notify %s", s.id)
            last = snaps[-1]
    except Exception:                                              # noqa: BLE001
        log.exception("Broadcast failed after %s players", done)
    return done


def list_for_user(uid: int, limit: int = 30, unread_only: bool = False) -> list[dict]:
    from google.cloud.firestore import Query

    q = db.get_db().collection(db.NOTIFICATIONS).where("uid", "==", uid)
    if unread_only:
        q = q.where("is_read", "==", False)
    docs = list(q.limit(500).stream())
    docs.sort(key=lambda s: s.to_dict().get("created_at") or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    out = []
    for doc in docs[:min(limit, 100)]:
        d = doc.to_dict()
        d["id"] = doc.id
        ts = d.get("created_at")
        d["created_at"] = ts.isoformat() if hasattr(ts, "isoformat") else None
        out.append(d)
    return out


def unread_count(uid: int) -> int:
    q = (db.get_db().collection(db.NOTIFICATIONS)
         .where("uid", "==", uid).where("is_read", "==", False))
    return q.count().get()[0][0].value


def mark_read(uid: int, notification_id: str | None = None) -> int:
    """Marks one (or all) of the player's own notifications as read. Returns how many changed."""
    fs = db.get_db()
    if notification_id:
        ref = fs.collection(db.NOTIFICATIONS).document(notification_id)
        snap = ref.get()
        if not snap.exists or snap.to_dict().get("uid") != uid:     # ownership check
            return 0
        if snap.to_dict().get("is_read"):
            return 0
        ref.update({"is_read": True})
        return 1
    batch, n = fs.batch(), 0
    for doc in (fs.collection(db.NOTIFICATIONS).where("uid", "==", uid)
                .where("is_read", "==", False).limit(400).stream()):
        batch.update(doc.reference, {"is_read": True})
        n += 1
    if n:
        batch.commit()
    return n


def deliver_due(send, limit: int = 25) -> dict:
    """Sends queued notifications. `send(telegram_id, text)` is supplied by the bot and must
    raise BotBlocked or any other Exception on failure. Returns counts for logging."""
    from firebase_admin import firestore

    fs = db.get_db()
    now = datetime.now(timezone.utc)
    counts = {"sent": 0, "failed": 0, "blocked": 0, "retry": 0}
    # One equality filter only (a range filter on another field would need a composite index).
    due = []
    for log_doc in fs.collection(db.NOTIFICATION_LOGS).where("status", "==", "queued").limit(300).stream():
        na = (log_doc.to_dict() or {}).get("next_attempt_at")
        if na is None or na <= now:
            due.append(log_doc)
    due.sort(key=lambda d: d.to_dict().get("next_attempt_at") or now)
    for log_doc in due[:limit]:
        lg = log_doc.to_dict()
        notif = fs.collection(db.NOTIFICATIONS).document(lg["notification_id"]).get()
        user = fs.collection(db.USERS).document(str(lg["uid"])).get()
        if not notif.exists or not user.exists:
            log_doc.reference.update({"status": "skipped", "last_error": "missing_record"})
            continue
        n, u = notif.to_dict(), user.to_dict()
        text = format_telegram_text(
            u.get("language", "bn"),
            {"bn": n["title_bn"], "en": n["title_en"]}, {"bn": n["body_bn"], "en": n["body_en"]})
        attempts = lg.get("attempts", 0) + 1
        try:
            send(int(lg["uid"]), text)
            log_doc.reference.update({"status": "sent", "attempts": attempts, "last_error": None,
                                      "sent_at": firestore.SERVER_TIMESTAMP})
            counts["sent"] += 1
        except Exception as exc:                                  # noqa: BLE001
            name = type(exc).__name__
            if name in ("TelegramForbiddenError", "BotBlocked"):
                fs.collection(db.USERS).document(str(lg["uid"])).update({"bot_blocked": True})
                log_doc.reference.update({"status": "blocked", "attempts": attempts,
                                          "last_error": name})
                counts["blocked"] += 1
                continue
            delay = next_attempt_delay(attempts)
            if delay is None:
                log_doc.reference.update({"status": "failed", "attempts": attempts,
                                          "last_error": name})
                counts["failed"] += 1
            else:
                log_doc.reference.update({
                    "attempts": attempts, "last_error": name,
                    "next_attempt_at": datetime.now(timezone.utc) + timedelta(seconds=delay)})
                counts["retry"] += 1
    return counts
