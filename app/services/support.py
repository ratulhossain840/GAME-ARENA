# app/services/support.py
"""Support ticket logic shared by the player API and the private team dashboard.

Privacy rule enforced here: a player can only ever load tickets whose `uid` equals their own,
and internal staff notes are never returned to players.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from app import db
from app.services import notifications, staff_events

_EPOCH = datetime.min.replace(tzinfo=timezone.utc)

log = logging.getLogger("game_arena.support")

CATEGORIES = ("problem", "technical", "payment_info", "game", "tournament", "other")
STATUSES = ("open", "in_progress", "waiting_user", "resolved")
PRIORITIES = ("low", "normal", "high", "urgent")
MAX_OPEN_TICKETS_PER_USER = 10
MAX_MESSAGES_PER_TICKET = 200

STATUS_LABEL = {
    "open": {"bn": "খোলা", "en": "Open"},
    "in_progress": {"bn": "প্রক্রিয়াধীন", "en": "In Progress"},
    "waiting_user": {"bn": "আপনার উত্তরের অপেক্ষায়", "en": "Waiting for You"},
    "resolved": {"bn": "সমাধান হয়েছে", "en": "Resolved"},
}


class SupportError(Exception):
    def __init__(self, code: str, http: int = 400):
        super().__init__(code)
        self.code, self.http = code, http


def ticket_code(n: int) -> str:
    return f"GA-T-{n:06d}"


def status_after_user_reply(current: str) -> str:
    """A player writing again re-opens a resolved ticket and returns it to the team's queue."""
    return "open" if current in ("resolved", "waiting_user") else current


def status_after_staff_reply(current: str) -> str:
    return "waiting_user" if current in ("open", "in_progress") else current


def _iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


def public_ticket(d: dict) -> dict:
    return {
        "ticket_code": d["ticket_code"], "category": d["category"], "subject": d["subject"],
        "status": d["status"], "status_label": STATUS_LABEL[d["status"]],
        "created_at": _iso(d.get("created_at")), "updated_at": _iso(d.get("updated_at")),
    }


def public_message(d: dict) -> dict:
    return {
        "id": d["id"], "from": "you" if d["sender_type"] == "user" else "team",
        "body": d["body"], "attachment_url": d.get("attachment_url"),
        "created_at": _iso(d.get("created_at")),
    }


def create_ticket(uid: int, category: str, subject: str, body: str,
                  attachment_url: str | None = None) -> dict:
    from firebase_admin import firestore

    if category not in CATEGORIES:
        raise SupportError("invalid_category")
    fs = db.get_db()
    open_count = (fs.collection(db.SUPPORT_TICKETS).where("uid", "==", uid)
                  .where("status", "in", ["open", "in_progress", "waiting_user"])
                  .count().get()[0][0].value)
    if open_count >= MAX_OPEN_TICKETS_PER_USER:
        raise SupportError("too_many_open_tickets", 429)

    code = ticket_code(db.next_sequence("ticket"))
    now = firestore.SERVER_TIMESTAMP
    t_ref = fs.collection(db.SUPPORT_TICKETS).document(code)
    batch = fs.batch()
    batch.set(t_ref, {
        "ticket_code": code, "uid": uid, "category": category, "subject": subject,
        "status": "open", "priority": "normal", "assigned_to": None,
        "last_sender": "user", "created_at": now, "updated_at": now,
    })
    batch.set(fs.collection(db.SUPPORT_MESSAGES).document(), {
        "ticket_code": code, "uid": uid, "sender_type": "user", "sender_staff_id": None,
        "body": body, "is_internal_note": False, "attachment_url": attachment_url,
        "created_at": now,
    })
    batch.commit()
    staff_events.record("ticket", f"{staff_events.who_uid(uid)} নতুন টিকেট খুলেছে {code}: {subject[:60]}", uid=uid, ref=code)
    return public_ticket({**t_ref.get().to_dict()})


def list_tickets(uid: int, limit: int = 30) -> list[dict]:
    from google.cloud.firestore import Query

    rows = [d.to_dict() for d in db.get_db().collection(db.SUPPORT_TICKETS).where("uid", "==", uid).limit(300).stream()]
    rows.sort(key=lambda r: r.get("updated_at") or _EPOCH, reverse=True)
    return [public_ticket(r) for r in rows[:min(limit, 50)]]


def _owned_ticket(uid: int, code: str):
    """The single choke point for player access. Same error for 'missing' and 'not yours',
    so ticket codes cannot be probed."""
    ref = db.get_db().collection(db.SUPPORT_TICKETS).document(code)
    snap = ref.get()
    if not snap.exists or snap.to_dict().get("uid") != uid:
        raise SupportError("ticket_not_found", 404)
    return ref, snap.to_dict()


def get_conversation(uid: int, code: str) -> dict:
    from google.cloud.firestore import Query

    _, ticket = _owned_ticket(uid, code)
    docs = list(db.get_db().collection(db.SUPPORT_MESSAGES).where("ticket_code", "==", code).limit(MAX_MESSAGES_PER_TICKET * 2).stream())
    docs.sort(key=lambda s: s.to_dict().get("created_at") or _EPOCH)
    msgs = []
    for doc in docs:
        d = doc.to_dict()
        if d.get("is_internal_note"):
            continue                                     # private team notes never reach the player
        d["id"] = doc.id
        msgs.append(public_message(d))
    return {"ticket": public_ticket(ticket), "messages": msgs}


def user_reply(uid: int, code: str, body: str, attachment_url: str | None = None) -> dict:
    from firebase_admin import firestore

    ref, ticket = _owned_ticket(uid, code)
    fs = db.get_db()
    count = (fs.collection(db.SUPPORT_MESSAGES).where("ticket_code", "==", code)
             .count().get()[0][0].value)
    if count >= MAX_MESSAGES_PER_TICKET:
        raise SupportError("conversation_full", 429)
    now = firestore.SERVER_TIMESTAMP
    batch = fs.batch()
    batch.set(fs.collection(db.SUPPORT_MESSAGES).document(), {
        "ticket_code": code, "uid": uid, "sender_type": "user", "sender_staff_id": None,
        "body": body, "is_internal_note": False, "attachment_url": attachment_url,
        "created_at": now,
    })
    batch.update(ref, {"status": status_after_user_reply(ticket["status"]),
                       "last_sender": "user", "updated_at": now})
    batch.commit()
    staff_events.record("ticket", f"{staff_events.who_uid(uid)} টিকেট {code} এ উত্তর দিয়েছে", uid=uid, ref=code)
    return get_conversation(uid, code)


def staff_reply(code: str, staff_id: str, body: str, internal: bool = False,
                attachment_url: str | None = None, new_status: str | None = None) -> dict:
    """Used by the team dashboard. A public reply always notifies the player on Telegram."""
    from firebase_admin import firestore

    if new_status is not None and new_status not in STATUSES:
        raise SupportError("invalid_status")
    fs = db.get_db()
    ref = fs.collection(db.SUPPORT_TICKETS).document(code)
    snap = ref.get()
    if not snap.exists:
        raise SupportError("ticket_not_found", 404)
    ticket = snap.to_dict()
    now = firestore.SERVER_TIMESTAMP
    batch = fs.batch()
    batch.set(fs.collection(db.SUPPORT_MESSAGES).document(), {
        "ticket_code": code, "uid": ticket["uid"], "sender_type": "staff",
        "sender_staff_id": staff_id, "body": body, "is_internal_note": internal,
        "attachment_url": attachment_url, "created_at": now,
    })
    if not internal:
        status = new_status or status_after_staff_reply(ticket["status"])
        batch.update(ref, {"status": status, "last_sender": "staff", "updated_at": now,
                           **({"resolved_at": now} if status == "resolved" else {})})
    batch.commit()
    if not internal:
        notify_reply(ticket["uid"], code, ticket["subject"])
    return {"ok": True}


def set_status(code: str, new_status: str, staff_id: str) -> None:
    """Resolve / reopen / move a ticket. Every status change notifies the player."""
    from firebase_admin import firestore

    if new_status not in STATUSES:
        raise SupportError("invalid_status")
    ref = db.get_db().collection(db.SUPPORT_TICKETS).document(code)
    snap = ref.get()
    if not snap.exists:
        raise SupportError("ticket_not_found", 404)
    ticket = snap.to_dict()
    if ticket["status"] == new_status:
        return
    upd = {"status": new_status, "updated_at": firestore.SERVER_TIMESTAMP}
    if new_status == "resolved":
        upd["resolved_at"] = firestore.SERVER_TIMESTAMP
    ref.update(upd)
    notify_status(ticket["uid"], code, ticket["subject"], new_status)


def notify_reply(uid: int, code: str, subject: str) -> None:
    notifications.notify(
        uid, "support",
        "সাপোর্ট টিমের উত্তর এসেছে", "Support team replied",
        f"আপনার টিকেট {code} ({subject})-এ নতুন উত্তর এসেছে। অ্যাপ খুলে কথোপকথন দেখুন।",
        f"There is a new reply on your ticket {code} ({subject}). Open the app to read it.",
        link=f"/support/{code}")


def notify_status(uid: int, code: str, subject: str, status: str) -> None:
    lbl = STATUS_LABEL[status]
    notifications.notify(
        uid, "support",
        "টিকেটের অবস্থা বদলেছে", "Ticket status changed",
        f"আপনার টিকেট {code} ({subject})-এর নতুন অবস্থা: {lbl['bn']}।",
        f"Your ticket {code} ({subject}) is now: {lbl['en']}.",
        link=f"/support/{code}")


# ───────────── team dashboard (permission checks happen in the staff router) ─────────────
def _staff_ticket(d: dict) -> dict:
    return {"ticket_code": d["ticket_code"], "uid": d["uid"], "category": d["category"],
            "subject": d["subject"], "status": d["status"], "priority": d.get("priority", "normal"),
            "assigned_to": d.get("assigned_to"), "last_sender": d.get("last_sender"),
            "created_at": _iso(d.get("created_at")), "updated_at": _iso(d.get("updated_at"))}


def list_for_staff(status: str | None = None, priority: str | None = None,
                   assigned_to: str | None = None, limit: int = 100) -> list[dict]:
    """Newest activity first. Filtering by priority/assignee happens after the query so no extra
    Firestore index is needed."""
    from google.cloud.firestore import Query

    q = db.get_db().collection(db.SUPPORT_TICKETS)
    if status:
        q = q.where("status", "==", status)
    raw = sorted((s.to_dict() for s in q.limit(500).stream()), key=lambda r: r.get("updated_at") or _EPOCH, reverse=True)
    rows = [_staff_ticket(r) for r in raw[:min(limit, 200)]]
    if priority:
        rows = [r for r in rows if r["priority"] == priority]
    if assigned_to == "none":
        rows = [r for r in rows if not r["assigned_to"]]
    elif assigned_to:
        rows = [r for r in rows if r["assigned_to"] == assigned_to]
    return rows


def get_for_staff(code: str) -> dict:
    """Full conversation INCLUDING private team notes, plus who the player is."""
    from google.cloud.firestore import Query

    fs = db.get_db()
    snap = fs.collection(db.SUPPORT_TICKETS).document(code).get()
    if not snap.exists:
        raise SupportError("ticket_not_found", 404)
    t = snap.to_dict()
    msgs = []
    ms = list(fs.collection(db.SUPPORT_MESSAGES).where("ticket_code", "==", code).limit(MAX_MESSAGES_PER_TICKET * 2).stream())
    ms.sort(key=lambda s: s.to_dict().get("created_at") or _EPOCH)
    for m in ms:
        d = m.to_dict()
        msgs.append({"id": m.id, "sender_type": d["sender_type"], "staff_id": d.get("sender_staff_id"),
                     "body": d["body"], "internal": bool(d.get("is_internal_note")),
                     "attachment_url": d.get("attachment_url"), "created_at": _iso(d.get("created_at"))})
    u = fs.collection(db.USERS).document(str(t["uid"])).get()
    ud = u.to_dict() if u.exists else {}
    return {"ticket": _staff_ticket(t),
            "player": {"uid": t["uid"], "player_id": ud.get("player_id"), "username": ud.get("username"),
                       "first_name": ud.get("first_name"), "status": ud.get("status"),
                       "bot_started": ud.get("bot_started"), "bot_blocked": ud.get("bot_blocked")},
            "messages": msgs}


def _update_ticket(code: str, changes: dict) -> None:
    from firebase_admin import firestore

    ref = db.get_db().collection(db.SUPPORT_TICKETS).document(code)
    if not ref.get().exists:
        raise SupportError("ticket_not_found", 404)
    ref.update({**changes, "updated_at": firestore.SERVER_TIMESTAMP})


def assign(code: str, staff_id: str | None) -> None:
    if staff_id is not None:
        s = db.get_db().collection(db.STAFF_ACCOUNTS).document(staff_id).get()
        if not s.exists or not s.to_dict().get("is_active", True):
            raise SupportError("staff_not_found", 404)
    _update_ticket(code, {"assigned_to": staff_id})


def set_priority(code: str, priority: str) -> None:
    if priority not in PRIORITIES:
        raise SupportError("invalid_priority")
    _update_ticket(code, {"priority": priority})


def set_category(code: str, category: str) -> None:
    if category not in CATEGORIES:
        raise SupportError("invalid_category")
    _update_ticket(code, {"category": category})
