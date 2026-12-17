# app/services/tournaments.py
"""Free Fire tournaments: listing, joining with a typed Free Fire UID, automatic rooms,
credential reveal, reminders, cancellation with refunds, and the participant list for staff.

GAME ARENA is not affiliated with Garena. Matches are played inside Free Fire custom rooms;
staff verify results by hand (see proofs.py). Entry fees and rewards are money (USD cents, see app/core/money.py).

How rooms fill: every join takes the next global slot number from the tournament document inside
ONE Firestore transaction, so slot 1..N goes to room 1, slot N+1..2N to room 2, and so on. A new
room (and its match ID) is created the moment its first player joins, which means "a full room
automatically opens the next one" with no race between simultaneous joins.

Anti-cheating bindings
  * A Free Fire UID can belong to only ONE GAME ARENA account (ff_uid_locks).
  * An account is bound to the first Free Fire UID it uses. Changing it needs staff (reset_ff_uid).
  * A Telegram account can join a tournament once.
"""
from __future__ import annotations

import base64
import logging
import re
import secrets
import time
from datetime import datetime, timedelta, timezone

from app import db
from app.config import settings
from app.core import money
from app.services import notifications, wallet

log = logging.getLogger("game_arena.tournaments")

MIN_PLAYERS, MAX_PLAYERS = 2, 100          # the team types any number per room
FF_UID_RE = re.compile(r"^[0-9]{6,14}$")     # ASCII only: \d would also match Bengali digits
_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_NAME_BAD = re.compile(r"[\x00-\x1f\x7f<>]")
REMINDER_MINUTES = 15
REVEAL_MINUTES_BEFORE = 15            # room ID and password appear this many minutes before the start
PROOF_WINDOW_MINUTES = 20             # result proofs are accepted this long after the match is marked finished
LIST_CACHE_SECONDS = 15
STATUS_FLOW = {"upcoming": {"live"}, "live": {"completed"}}


class TournamentError(Exception):
    def __init__(self, code: str, http: int = 400):
        super().__init__(code)
        self.code, self.http = code, http


# ───────────── pure logic (unit tested) ─────────────
def normalize_digits(raw: str) -> str:
    """Players in Bangladesh may type ১২৩ — turn it into 123 so one UID has exactly one spelling."""
    return (raw or "").strip().translate(_BN_DIGITS)


def clean_ff_name(raw: str) -> str:
    name = _NAME_BAD.sub("", raw or "").strip()
    name = re.sub(r"\s+", " ", name)
    if not 2 <= len(name) <= 30:
        raise TournamentError("invalid_ff_name")
    return name


def slot_for(joined_before: int, capacity: int) -> tuple[int, int]:
    """(room_no, slot_in_room) for the next player, both 1-based."""
    return joined_before // capacity + 1, joined_before % capacity + 1


def room_progress(joined: int, capacity: int, max_rooms: int) -> dict:
    """What the player sees before joining: the room that will receive the next player."""
    total_capacity = capacity * max_rooms
    if joined >= total_capacity:
        return {"room_no": max_rooms, "filled": capacity, "slots_left": 0, "full": True}
    room_no, slot = slot_for(joined, capacity)
    return {"room_no": room_no, "filled": slot - 1, "slots_left": capacity - (slot - 1), "full": False}


def plan_join(t: dict, now: datetime, *, uid: int, ff_uid: str, already_joined: bool,
              lock_owner: int | None, bound_ff_uid: str | None) -> dict:
    """Decides whether a join is allowed. Pure, so every rule is testable without Firestore."""
    if t.get("status") != "upcoming":
        raise TournamentError("tournament_not_open", 409)
    if now >= t["starts_at"]:
        raise TournamentError("registration_closed", 409)
    if already_joined:
        raise TournamentError("already_joined", 409)
    if lock_owner is not None and lock_owner != uid:
        raise TournamentError("ff_uid_used_by_another_account", 409)
    if bound_ff_uid and bound_ff_uid != ff_uid:
        raise TournamentError("ff_uid_differs_from_your_registered_uid", 409)
    joined = int(t.get("joined_count", 0))
    cap = int(t["player_count"])
    if joined >= cap * int(t.get("max_rooms", 25)):
        raise TournamentError("tournament_full", 409)
    room_no, slot = slot_for(joined, cap)
    return {"room_no": room_no, "slot": slot, "global_slot": joined + 1, "capacity": cap}


def reveal_time(starts_at: datetime) -> datetime:
    return starts_at - timedelta(minutes=REVEAL_MINUTES_BEFORE)


def _fernet():
    import hashlib
    from cryptography.fernet import Fernet
    raw = settings.field_encryption_key.strip()
    try:
        return Fernet(raw.encode())                       # a real Fernet key works as is
    except Exception:                                     # noqa: BLE001
        # Any long passphrase is accepted too (handy when you only have a phone): derive a key from it.
        return Fernet(base64.urlsafe_b64encode(hashlib.sha256(raw.encode()).digest()))


def seal(text: str) -> str:
    """Encrypts room credentials at rest when FIELD_ENCRYPTION_KEY is set."""
    if not text:
        return ""
    if not settings.field_encryption_key:
        return "plain:" + base64.b64encode(text.encode()).decode()
    return "enc:" + _fernet().encrypt(text.encode()).decode()


def unseal(token: str | None) -> str:
    if not token:
        return ""
    if token.startswith("plain:"):
        return base64.b64decode(token[6:]).decode()
    if token.startswith("enc:"):
        return _fernet().decrypt(token[4:].encode()).decode()
    return ""


def _iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


def public_tournament(tid: str, d: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    cap, joined = int(d["player_count"]), int(d.get("joined_count", 0))
    max_rooms = int(d.get("max_rooms", 25))
    prog = room_progress(joined, cap, max_rooms)
    return {
        "id": tid, "game_id": "freefire", "title_bn": d["title_bn"], "title_en": d["title_en"],
        "status": d["status"], "player_count": cap, "joined_count": joined,
        "current_room": prog, "entry_cents": d.get("entry_cents", 0),
        "prize_cents": d.get("prize_cents", 0), "kill_cents": d.get("kill_cents", 0),
        "booyah_cents": d.get("booyah_cents", 0), "rules_bn": d.get("rules_bn", ""),
        "rules_en": d.get("rules_en", ""), "starts_at": _iso(d["starts_at"]),
        "joinable": d["status"] == "upcoming" and now < d["starts_at"] and not prog["full"],
        "reveal_minutes": REVEAL_MINUTES_BEFORE, "proof_window_minutes": PROOF_WINDOW_MINUTES,
        "completed_at": _iso(d.get("completed_at")),
    }


# ───────────── reading ─────────────
_cache: dict[str, tuple[float, list]] = {}


def list_public(status: str, limit: int = 20) -> list[dict]:
    from google.cloud.firestore import Query

    if status not in ("upcoming", "live", "completed"):
        raise TournamentError("invalid_status")
    hit = _cache.get(status)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    docs = [(s.id, s.to_dict()) for s in db.get_db().collection(db.TOURNAMENTS).where("status", "==", status).limit(300).stream()]
    docs.sort(key=lambda r: r[1]["starts_at"], reverse=(status != "upcoming"))
    items = [public_tournament(i, d) for i, d in docs[:min(limit, 60)]]
    _cache[status] = (time.monotonic() + LIST_CACHE_SECONDS, items)
    return items


def get_public(tid: str) -> dict:
    snap = db.get_db().collection(db.TOURNAMENTS).document(tid).get()
    if not snap.exists:
        raise TournamentError("tournament_not_found", 404)
    return public_tournament(tid, snap.to_dict())


def my_tournament_ids(uid: int) -> set[str]:
    q = (db.get_db().collection(db.TOURNAMENT_PLAYERS).where("uid", "==", uid)
         .select(["tournament_id"]).limit(100))
    return {s.to_dict()["tournament_id"] for s in q.stream()}


def my_registrations(uid: int) -> list[dict]:
    fs = db.get_db()
    regs = [s.to_dict() for s in fs.collection(db.TOURNAMENT_PLAYERS).where("uid", "==", uid).limit(50).stream()]
    if not regs:
        return []
    refs = [fs.collection(db.TOURNAMENTS).document(r["tournament_id"]) for r in regs]
    tmap = {s.id: s.to_dict() for s in fs.get_all(refs) if s.exists}
    out = []
    for r in regs:
        t = tmap.get(r["tournament_id"])
        if t is None:
            continue
        out.append({
            "tournament": public_tournament(r["tournament_id"], t),
            "registration": {"room_no": r["room_no"], "slot_no": r["slot_no"],
                             "match_code": r["match_code"], "ff_uid": r["ff_uid"],
                             "ff_name": r["ff_name"], "status": r["status"]},
        })
    out.sort(key=lambda x: x["tournament"]["starts_at"], reverse=True)
    return out


# ───────────── joining ─────────────
def _join_tx(fs, uid: int, tid: str, ff_uid: str, ff_name: str, entry: int) -> dict:
    from firebase_admin import firestore

    tref = fs.collection(db.TOURNAMENTS).document(tid)
    pref = fs.collection(db.TOURNAMENT_PLAYERS).document(f"{tid}__{uid}")
    lref = fs.collection(db.FF_UID_LOCKS).document(ff_uid)
    uref = fs.collection(db.USERS).document(str(uid))

    @firestore.transactional
    def _run(tx):
        t_snap = tref.get(transaction=tx)
        if not t_snap.exists:
            raise TournamentError("tournament_not_found", 404)
        t = t_snap.to_dict()
        if int(t.get("entry_cents", 0)) != entry:      # staff changed the price while this player was joining
            raise TournamentError("price_changed", 409)
        p_snap = pref.get(transaction=tx)
        l_snap = lref.get(transaction=tx)
        u_snap = uref.get(transaction=tx)
        plan = plan_join(
            t, datetime.now(timezone.utc), uid=uid, ff_uid=ff_uid, already_joined=p_snap.exists,
            lock_owner=(l_snap.to_dict().get("uid") if l_snap.exists else None),
            bound_ff_uid=(u_snap.to_dict() or {}).get("ff_uid"))
        room_no, slot, cap = plan["room_no"], plan["slot"], plan["capacity"]
        room_code, match_code = f"{tid}-R{room_no}", f"M-{tid}-{room_no}"
        room_ref = fs.collection(db.GAME_ROOMS).document(room_code)
        now = firestore.SERVER_TIMESTAMP
        if slot == 1:                                         # first player opens the room + match
            tx.set(room_ref, {"room_code": room_code, "tournament_id": tid, "room_no": room_no,
                              "capacity": cap, "filled": 1, "status": "open", "match_code": match_code,
                              "room_id_enc": "", "room_password_enc": "",
                              "reveal_at": reveal_time(t["starts_at"]), "created_at": now})
            tx.set(fs.collection(db.MATCHES).document(match_code), {
                "match_code": match_code, "room_code": room_code, "tournament_id": tid,
                "game_id": "freefire", "status": "scheduled", "scheduled_at": t["starts_at"],
                "created_at": now})
        else:
            tx.update(room_ref, {"filled": slot, "status": "full" if slot == cap else "open"})
        tx.update(tref, {"joined_count": plan["global_slot"]})
        tx.set(pref, {"tournament_id": tid, "uid": uid, "room_code": room_code, "room_no": room_no,
                      "slot_no": slot, "match_code": match_code, "ff_uid": ff_uid, "ff_name": ff_name,
                      "status": "registered", "entry_paid": entry, "joined_at": now})
        if not l_snap.exists:
            tx.set(lref, {"uid": uid, "first_seen": now})
        tx.update(uref, {"ff_uid": ff_uid})
        return {"room_no": room_no, "slot_no": slot, "room_code": room_code, "match_code": match_code}

    return _run(fs.transaction())


def join(uid: int, tid: str, ff_uid_raw: str, ff_name_raw: str) -> dict:
    ff_uid = normalize_digits(str(ff_uid_raw))
    if not FF_UID_RE.match(ff_uid):
        raise TournamentError("invalid_ff_uid")
    ff_name = clean_ff_name(ff_name_raw)
    fs = db.get_db()
    snap = fs.collection(db.TOURNAMENTS).document(tid).get()
    if not snap.exists:
        raise TournamentError("tournament_not_found", 404)
    t = snap.to_dict()
    if t["status"] != "upcoming" or datetime.now(timezone.utc) >= t["starts_at"]:
        raise TournamentError("registration_closed", 409)
    entry = int(t.get("entry_cents", 0))
    suffix = secrets.token_hex(6)          # a fresh key per attempt: a refund must never block a retry
    if entry > 0:
        wallet.apply_tx(uid, "balance", -entry, "ff_entry", key=f"ff_entry_{tid}_{suffix}",
                        ref_type="tournament", ref_id=tid)
    try:
        result = _join_tx(fs, uid, tid, ff_uid, ff_name, entry)
    except Exception:
        if entry > 0:
            try:
                wallet.apply_tx(uid, "balance", entry, "ff_entry_refund", key=f"ff_entryfail_{tid}_{suffix}",
                                ref_type="tournament", ref_id=tid, note="Join failed")
            except Exception:                                  # noqa: BLE001
                log.critical("REFUND FAILED uid=%s tournament=%s amount=%s", uid, tid, entry, exc_info=True)
        raise
    _cache.clear()
    notifications.notify(
        uid, "tournament", "টুর্নামেন্টে নিবন্ধন সফল", "Tournament registration confirmed",
        f"আপনি {t['title_bn']}-এ রুম {result['room_no']}, স্লট {result['slot_no']}-এ নিবন্ধিত হয়েছেন। "
        f"ম্যাচ আইডি: {result['match_code']}।",
        f"You are registered for {t['title_en']} in room {result['room_no']}, slot {result['slot_no']}. "
        f"Match ID: {result['match_code']}.", link=f"/tournaments/{tid}")
    return result


def room_for_user(uid: int, tid: str) -> dict:
    """Room details for a registered player. ID and password appear only after the reveal time."""
    fs = db.get_db()
    p = fs.collection(db.TOURNAMENT_PLAYERS).document(f"{tid}__{uid}").get()
    if not p.exists:
        raise TournamentError("not_registered", 404)
    reg = p.to_dict()
    t = fs.collection(db.TOURNAMENTS).document(tid).get().to_dict()
    room = fs.collection(db.GAME_ROOMS).document(reg["room_code"]).get().to_dict()
    now = datetime.now(timezone.utc)
    revealed = (t["status"] in ("upcoming", "live") and reg["status"] == "registered"
                and now >= room["reveal_at"] and bool(room.get("room_id_enc")))
    out = {"room_no": room["room_no"], "slot_no": reg["slot_no"], "match_code": reg["match_code"],
           "reveal_at": _iso(room["reveal_at"]), "revealed": revealed, "tournament_status": t["status"]}
    if revealed:
        out.update({"room_id": unseal(room["room_id_enc"]),
                    "room_password": unseal(room["room_password_enc"])})
    return out


# ───────────── staff operations (permission checks happen in the staff router) ─────────────
def create_tournament(staff_id: str, data: dict) -> str:
    from firebase_admin import firestore

    pc = data["player_count"]
    if isinstance(pc, bool) or not isinstance(pc, int) or not MIN_PLAYERS <= pc <= MAX_PLAYERS:
        raise TournamentError("invalid_player_count")
    if data["starts_at"] <= datetime.now(timezone.utc) + timedelta(minutes=5):
        raise TournamentError("start_time_too_soon")
    tid = f"T{db.next_sequence('tournament'):05d}"
    db.get_db().collection(db.TOURNAMENTS).document(tid).set({
        "game_id": "freefire", "title_bn": data["title_bn"], "title_en": data["title_en"],
        "player_count": data["player_count"], "entry_cents": int(data.get("entry_cents", 0)),
        "prize_cents": int(data.get("prize_cents", 0)), "kill_cents": int(data.get("kill_cents", 0)),
        "booyah_cents": int(data.get("booyah_cents", 0)), "rules_bn": data.get("rules_bn", ""),
        "rules_en": data.get("rules_en", ""), "starts_at": data["starts_at"], "status": "upcoming",
        "joined_count": 0, "max_rooms": int(data.get("max_rooms", 25)), "reminder_sent": False,
        "created_by": staff_id, "created_at": firestore.SERVER_TIMESTAMP})
    _cache.clear()
    _announce_new(tid, data)
    return tid


def _announce_new(tid: str, data: dict) -> None:
    """Tells every player (app + bot) about the new tournament and queues a channel post. Never raises."""
    import threading

    from app.services import channel

    try:
        t = {"title_bn": data["title_bn"], "title_en": data["title_en"], "starts_at": data["starts_at"],
             "player_count": data["player_count"], "entry_cents": int(data.get("entry_cents", 0)),
             "prize_cents": int(data.get("prize_cents", 0)), "kill_cents": int(data.get("kill_cents", 0)),
             "booyah_cents": int(data.get("booyah_cents", 0))}
        det = channel.tournament_details(t)
        bn = (f"{t['title_bn']}\n\n" + "\n".join(det["bn"]) +
              "\n\n🔐 রুম আইডি ও পাসওয়ার্ড ম্যাচ শুরুর ১৫ মিনিট আগে অ্যাপে দেখা যাবে। অ্যাপ খুলে জয়েন করুন।")
        en = (f"{t['title_en']}\n\n" + "\n".join(det["en"]) +
              "\n\n🔐 Room ID and password appear in the app 15 minutes before the start. Open the app to join.")
        threading.Thread(target=notifications.broadcast, daemon=True, name=f"announce-{tid}",
                         args=("tournament", "🔥 নতুন টুর্নামেন্ট!", "🔥 New tournament!", bn, en),
                         kwargs={"link": f"/tournaments/{tid}"}).start()
        channel.enqueue(f"tour_new_{tid}", channel.new_tournament_post(t))
    except Exception:                                            # noqa: BLE001
        log.exception("Could not announce tournament %s", tid)


def set_room_credentials(room_code: str, room_id: str, room_password: str) -> None:
    ref = db.get_db().collection(db.GAME_ROOMS).document(room_code)
    if not ref.get().exists:
        raise TournamentError("room_not_found", 404)
    if not (3 <= len(room_id) <= 40) or not (1 <= len(room_password) <= 40):
        raise TournamentError("invalid_credentials")
    ref.update({"room_id_enc": seal(room_id), "room_password_enc": seal(room_password)})


def _participants_raw(tid: str) -> list[dict]:
    q = db.get_db().collection(db.TOURNAMENT_PLAYERS).where("tournament_id", "==", tid).limit(1000)
    return [s.to_dict() for s in q.stream()]


def participants_for_staff(tid: str) -> list[dict]:
    """Who plays in which room, with the details staff need to check the lobby."""
    fs = db.get_db()
    regs = _participants_raw(tid)
    refs = [fs.collection(db.USERS).document(str(r["uid"])) for r in regs]
    users = {s.id: s.to_dict() for s in fs.get_all(refs) if s.exists} if refs else {}
    rows = []
    for r in regs:
        u = users.get(str(r["uid"]), {})
        rows.append({"room_no": r["room_no"], "slot_no": r["slot_no"], "match_code": r["match_code"],
                     "uid": r["uid"], "player_id": u.get("player_id"), "telegram_username": u.get("username"),
                     "telegram_name": u.get("first_name"), "ff_uid": r["ff_uid"], "ff_name": r["ff_name"],
                     "status": r["status"], "account_status": u.get("status"),
                     "notice_accepted": bool(u.get("notice_ack_version"))})
    rows.sort(key=lambda x: (x["room_no"], x["slot_no"]))
    return rows


def _notify_participants(tid: str, category: str, bn_title: str, en_title: str, bn: str, en: str) -> int:
    n = 0
    for r in _participants_raw(tid):
        if r["status"] == "registered":
            notifications.notify(r["uid"], category, bn_title, en_title, bn, en, link=f"/tournaments/{tid}")
            n += 1
    return n


def set_status(tid: str, new_status: str) -> None:
    ref = db.get_db().collection(db.TOURNAMENTS).document(tid)
    snap = ref.get()
    if not snap.exists:
        raise TournamentError("tournament_not_found", 404)
    t = snap.to_dict()
    if new_status not in STATUS_FLOW.get(t["status"], set()):
        raise TournamentError("invalid_status_change", 409)
    ref.update({"status": new_status, **({"completed_at": datetime.now(timezone.utc)} if new_status == "completed" else {})})
    _cache.clear()
    if new_status == "live":
        try:
            from app.services import channel

            channel.enqueue(f"live_{tid}", channel.match_live_post(t, int(t.get("joined_count", 0))))
        except Exception:                                      # noqa: BLE001
            log.exception("Channel post for %s failed", tid)
        _notify_participants(tid, "match", "ম্যাচ শুরু হয়েছে", "Match is live",
                             f"{t['title_bn']} শুরু হয়েছে। রুমের তথ্য অ্যাপে দেখুন।",
                             f"{t['title_en']} has started. Check the room details in the app.")
    elif new_status == "completed":
        _notify_participants(tid, "match", "ম্যাচ শেষ", "Match finished",
                             f"{t['title_bn']} শেষ হয়েছে। আগামী {PROOF_WINDOW_MINUTES} মিনিটের মধ্যে অ্যাপে কিল ও বুইয়ার স্ক্রিনশট জমা দিন, দেরিতে নেওয়া হবে না।",
                             f"{t['title_en']} has finished. Submit your kills and Booyah screenshot in the app within {PROOF_WINDOW_MINUTES} minutes; late proofs are not accepted.")


def cancel_tournament(tid: str, reason: str) -> dict:
    """Cancels and refunds every entry. Safe to run again: refunds are idempotent."""
    fs = db.get_db()
    ref = fs.collection(db.TOURNAMENTS).document(tid)
    snap = ref.get()
    if not snap.exists:
        raise TournamentError("tournament_not_found", 404)
    t = snap.to_dict()
    if t["status"] == "completed":
        raise TournamentError("already_completed", 409)
    ref.update({"status": "cancelled", "cancel_reason": reason[:300]})
    _cache.clear()
    entry, refunded, failed = int(t.get("entry_cents", 0)), 0, 0
    for r in _participants_raw(tid):
        if r["status"] == "refunded":
            continue
        try:
            paid = int(r.get("entry_paid", entry))
            if paid > 0:
                wallet.apply_tx(r["uid"], "balance", paid, "ff_refund", key=f"ff_refund_{tid}",
                                ref_type="tournament", ref_id=tid, note="Tournament cancelled")
            fs.collection(db.TOURNAMENT_PLAYERS).document(f"{tid}__{r['uid']}").update({"status": "refunded"})
            notifications.notify(
                r["uid"], "tournament", "টুর্নামেন্ট বাতিল হয়েছে", "Tournament cancelled",
                f"{t['title_bn']} বাতিল করা হয়েছে। আপনার {money.format_usd(paid)} ফেরত দেওয়া হয়েছে।",
                f"{t['title_en']} was cancelled. Your {money.format_usd(paid)} has been refunded.", link=f"/tournaments/{tid}")
            refunded += 1
        except Exception:                                      # noqa: BLE001
            log.exception("Refund failed uid=%s tournament=%s", r["uid"], tid)
            failed += 1
    return {"refunded": refunded, "failed": failed}


def reset_ff_uid(uid: int) -> None:
    """Staff action: unbind a player's Free Fire UID (for example after a typing mistake)."""
    from google.cloud.firestore import DELETE_FIELD

    fs = db.get_db()
    uref = fs.collection(db.USERS).document(str(uid))
    snap = uref.get()
    if not snap.exists:
        raise TournamentError("user_not_found", 404)
    old = snap.to_dict().get("ff_uid")
    if old:
        lock = fs.collection(db.FF_UID_LOCKS).document(old)
        if lock.get().exists and lock.get().to_dict().get("uid") == uid:
            lock.delete()
    uref.update({"ff_uid": DELETE_FIELD})


def reminder_sweep() -> int:
    """Sends the 'starts soon' reminder once per tournament. Called by the bot worker every minute."""
    fs = db.get_db()
    now = datetime.now(timezone.utc)
    soon = now + timedelta(minutes=REMINDER_MINUTES)
    q = fs.collection(db.TOURNAMENTS).where("status", "==", "upcoming").limit(200)
    sent = 0
    for s in q.stream():
        t = s.to_dict()
        if t.get("reminder_sent") or t["starts_at"] <= now or t["starts_at"] > soon:
            continue
        s.reference.update({"reminder_sent": True})            # mark first: never remind twice
        mins = max(1, int((t["starts_at"] - now).total_seconds() // 60))
        sent += _notify_participants(
            s.id, "tournament", "ম্যাচ শুরু হতে চলেছে", "Match starting soon",
            f"{t['title_bn']} আর প্রায় {mins} মিনিট পরে শুরু হবে। অ্যাপ খুলে রুমের তথ্য দেখুন।",
            f"{t['title_en']} starts in about {mins} minutes. Open the app for the room details.")
    return sent


def list_all_for_staff(limit: int = 50) -> list[dict]:
    """Every status including cancelled, newest start first."""
    from google.cloud.firestore import Query

    q = (db.get_db().collection(db.TOURNAMENTS).order_by("starts_at", direction=Query.DESCENDING)
         .limit(min(limit, 100)))
    out = []
    for s in q.stream():
        d = s.to_dict()
        out.append({**public_tournament(s.id, d), "cancel_reason": d.get("cancel_reason")})
    return out


def rooms_for_staff(tid: str) -> list[dict]:
    q = db.get_db().collection(db.GAME_ROOMS).where("tournament_id", "==", tid).limit(100)
    rooms = [{"room_code": d["room_code"], "room_no": d["room_no"], "match_code": d["match_code"],
              "filled": d["filled"], "capacity": d["capacity"], "status": d["status"],
              "credentials_set": bool(d.get("room_id_enc")), "reveal_at": _iso(d["reveal_at"])}
             for d in (s.to_dict() for s in q.stream())]
    rooms.sort(key=lambda r: r["room_no"])
    return rooms


MONEY_FIELDS = ("entry_cents", "prize_cents", "kill_cents", "booyah_cents")


def update_prices(tid: str, changes: dict) -> dict:
    """Staff change entry fee / prize pool / per-kill and Booyah rewards. Allowed only before the match
    starts being decided (upcoming or live). Players who already joined keep what they paid (entry_paid),
    so a later cancel refunds each of them exactly."""
    ref = db.get_db().collection(db.TOURNAMENTS).document(tid)
    snap = ref.get()
    if not snap.exists:
        raise TournamentError("tournament_not_found", 404)
    t = snap.to_dict()
    if t["status"] not in ("upcoming", "live"):
        raise TournamentError("tournament_not_editable", 409)
    clean = {}
    for k, v in changes.items():
        if k not in MONEY_FIELDS or isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= money.MAX_CENTS:
            raise TournamentError("invalid_amount")
        clean[k] = v
    if "entry_cents" in clean and t["status"] != "upcoming":
        raise TournamentError("entry_fee_locked", 409)
    if not clean:
        raise TournamentError("nothing_to_change")
    ref.update(clean)
    _cache.clear()
    return {k: clean[k] for k in clean}
