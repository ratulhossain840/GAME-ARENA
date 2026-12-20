# app/services/tournaments.py
"""Free Fire and Ludo King tournaments: listing, joining, automatic rooms,
credential reveal, reminders, cancellation with refunds, and the participant list for staff.

Two games share this code (the tournament document's `game_id`; older documents without it are Free Fire):
  * freefire - typed Free Fire UID, room ID + password 15 minutes before the start, 2-100 players per room.
  * ludo     - no UID (the Telegram name is used), room ID only 5 minutes before the start, exactly 4 players,
               ONE room per match, only the winner is paid (booyah_cents holds the winner's prize).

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
from app.services import notifications, staff_events, wallet

log = logging.getLogger("game_arena.tournaments")

MIN_PLAYERS, MAX_PLAYERS = 2, 100          # the team types any number per room
FF_UID_RE = re.compile(r"^[0-9]{6,14}$")     # ASCII only: \d would also match Bengali digits
_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_NAME_BAD = re.compile(r"[\x00-\x1f\x7f<>]")
REMINDER_MINUTES = 15
STAFF_REMINDER_MINUTES = 30           # the team is reminded this long before a match is due to start
REVEAL_MINUTES_BEFORE = 15            # Free Fire: room ID and password appear this many minutes before the start
GAMES = {
    "freefire": {"reveal_minutes": 15, "needs_uid": True, "has_password": True},
    "ludo": {"reveal_minutes": 5, "needs_uid": False, "has_password": False, "players": 4},
}
LUDO_PLAYERS = 4
LUDO_MAX_BATCH = 60                   # matches created in one go
PROOF_WINDOW_MINUTES = 20             # result proofs are accepted this long after the match is marked finished
LIST_CACHE_SECONDS = 45               # Firestore free plan: fewer reads. Joins and edits clear the cache at once.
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


def game_of(d: dict | None) -> str:
    g = (d or {}).get("game_id", "freefire")
    return g if g in GAMES else "freefire"


def plan_join(t: dict, now: datetime, *, uid: int, ff_uid: str | None, already_joined: bool,
              lock_owner: int | None, bound_ff_uid: str | None) -> dict:
    """Decides whether a join is allowed. Pure, so every rule is testable without Firestore."""
    if t.get("status") != "upcoming":
        raise TournamentError("tournament_not_open", 409)
    if now >= t["starts_at"]:
        raise TournamentError("registration_closed", 409)
    if already_joined:
        raise TournamentError("already_joined", 409)
    if GAMES[game_of(t)]["needs_uid"]:                  # Ludo has no UID, so no UID rules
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


def reveal_time(starts_at: datetime, game: str = "freefire") -> datetime:
    return starts_at - timedelta(minutes=GAMES.get(game, GAMES["freefire"])["reveal_minutes"])


def reminder_minutes(game: str) -> int:
    """The 'starting soon' notice goes out exactly when the room details appear."""
    return GAMES.get(game, GAMES["freefire"])["reveal_minutes"]


def ludo_name(user: dict | None, uid: int) -> str:
    """Ludo has no UID: the player is identified by the Telegram name on the account."""
    u = user or {}
    raw = u.get("first_name") or u.get("username") or u.get("player_id") or f"Player {uid}"
    name = re.sub(r"\s+", " ", _NAME_BAD.sub("", str(raw))).strip()[:30]
    return name if len(name) >= 2 else f"Player {uid}"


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
    game = game_of(d)
    cfg = GAMES[game]
    return {
        "id": tid, "game_id": game, "title_bn": d["title_bn"], "title_en": d["title_en"],
        "status": d["status"], "player_count": cap, "joined_count": joined,
        "current_room": prog, "entry_cents": d.get("entry_cents", 0),
        "prize_cents": d.get("prize_cents", 0), "kill_cents": d.get("kill_cents", 0),
        "booyah_cents": d.get("booyah_cents", 0), "rules_bn": d.get("rules_bn", ""),
        "rules_en": d.get("rules_en", ""), "starts_at": _iso(d["starts_at"]),
        "joinable": d["status"] == "upcoming" and now < d["starts_at"] and not prog["full"],
        "reveal_minutes": cfg["reveal_minutes"], "proof_window_minutes": PROOF_WINDOW_MINUTES,
        "needs_uid": cfg["needs_uid"], "has_password": cfg["has_password"],
        "completed_at": _iso(d.get("completed_at")),
        "free_requires_paid_entry": int(d.get("entry_cents", 0)) == 0,
    }


# ───────────── reading ─────────────
_cache: dict[str, tuple[float, list]] = {}      # status -> (expires, [(id, doc)])


def list_public(status: str, limit: int = 100, game: str | None = None) -> list[dict]:
    if status not in ("upcoming", "live", "completed"):
        raise TournamentError("invalid_status")
    if game is not None and game not in GAMES:
        raise TournamentError("invalid_game")
    hit = _cache.get(status)
    if not hit or hit[0] <= time.monotonic():
        docs = [(s.id, s.to_dict()) for s in db.get_db().collection(db.TOURNAMENTS).where("status", "==", status).limit(300).stream()]
        docs.sort(key=lambda r: r[1]["starts_at"], reverse=(status != "upcoming"))
        hit = (time.monotonic() + LIST_CACHE_SECONDS, docs)       # one read serves both games
        _cache[status] = hit
    now = datetime.now(timezone.utc)
    docs = [r for r in hit[1] if game is None or game_of(r[1]) == game]
    return [public_tournament(i, d, now) for i, d in docs[:min(limit, 100)]]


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
def _join_tx(fs, uid: int, tid: str, ff_uid: str | None, ff_name: str | None, entry: int) -> dict:
    """Free Fire: ff_uid + ff_name typed by the player. Ludo: ff_uid is None and ff_name is the typed Ludo King
    profile name (or ID); the same name cannot be used twice inside one match, so nobody can pose as another player."""
    from firebase_admin import firestore

    tref = fs.collection(db.TOURNAMENTS).document(tid)
    pref = fs.collection(db.TOURNAMENT_PLAYERS).document(f"{tid}__{uid}")
    lref = fs.collection(db.FF_UID_LOCKS).document(ff_uid) if ff_uid else None
    uref = fs.collection(db.USERS).document(str(uid))
    nref = fs.collection("ludo_name_locks").document(f"{tid}__{_name_key(ff_name or '')}")

    @firestore.transactional
    def _run(tx):
        t_snap = tref.get(transaction=tx)
        if not t_snap.exists:
            raise TournamentError("tournament_not_found", 404)
        t = t_snap.to_dict()
        if int(t.get("entry_cents", 0)) != entry:      # staff changed the price while this player was joining
            raise TournamentError("price_changed", 409)
        p_snap = pref.get(transaction=tx)
        game = game_of(t)
        uses_uid = GAMES[game]["needs_uid"]
        if uses_uid and not ff_uid:
            raise TournamentError("invalid_ff_uid")
        if not uses_uid and not ff_name:
            raise TournamentError("invalid_ff_name")
        n_snap = nref.get(transaction=tx) if not uses_uid else None
        l_snap = lref.get(transaction=tx) if (uses_uid and lref is not None) else None
        u_snap = uref.get(transaction=tx)
        udata = u_snap.to_dict() or {}
        plan = plan_join(
            t, datetime.now(timezone.utc), uid=uid, ff_uid=ff_uid, already_joined=p_snap.exists,
            lock_owner=(l_snap.to_dict().get("uid") if (l_snap is not None and l_snap.exists) else None),
            bound_ff_uid=udata.get("ff_uid"))
        if n_snap is not None and n_snap.exists and (n_snap.to_dict() or {}).get("uid") != uid:
            raise TournamentError("ludo_name_taken_in_this_match", 409)
        room_no, slot, cap = plan["room_no"], plan["slot"], plan["capacity"]
        room_code, match_code = f"{tid}-R{room_no}", f"M-{tid}-{room_no}"
        room_ref = fs.collection(db.GAME_ROOMS).document(room_code)
        r_snap = room_ref.get(transaction=tx)                 # a read: must stay above every write below
        now = firestore.SERVER_TIMESTAMP
        if slot == 1:                                         # first player opens the room + match
            if r_snap.exists:                                 # room 1 is made with the match: keep the Room ID staff already typed
                tx.update(room_ref, {"capacity": cap, "filled": 1, "status": "open"})
            else:
                tx.set(room_ref, room_doc(tid, room_no, cap, match_code, t["starts_at"], game, filled=1))
            tx.set(fs.collection(db.MATCHES).document(match_code), {
                "match_code": match_code, "room_code": room_code, "tournament_id": tid,
                "game_id": game, "status": "scheduled", "scheduled_at": t["starts_at"],
                "created_at": now})
        else:
            tx.update(room_ref, {"filled": slot, "status": "full" if slot == cap else "open"})
        tx.update(tref, {"joined_count": plan["global_slot"]})
        tx.set(pref, {"tournament_id": tid, "uid": uid, "room_code": room_code, "room_no": room_no,
                      "slot_no": slot, "match_code": match_code, "ff_uid": ff_uid, "ff_name": ff_name,
                      "status": "registered", "entry_paid": entry, "joined_at": now})
        if uses_uid:
            if not l_snap.exists:
                tx.set(lref, {"uid": uid, "first_seen": now})
            tx.update(uref, {"ff_uid": ff_uid})
        else:
            tx.set(nref, {"uid": uid, "name": ff_name, "tournament_id": tid, "created_at": now})
        return {"room_no": room_no, "slot_no": slot, "room_code": room_code, "match_code": match_code}

    return _run(fs.transaction())


def room_doc(tid: str, room_no: int, cap: int, match_code: str, starts_at: datetime, game: str, filled: int = 0) -> dict:
    from firebase_admin import firestore

    return {"room_code": f"{tid}-R{room_no}", "tournament_id": tid, "room_no": room_no, "capacity": cap,
            "filled": filled, "status": "open", "match_code": match_code, "room_id_enc": "", "room_password_enc": "",
            "reveal_at": reveal_time(starts_at, game), "game_id": game, "created_at": firestore.SERVER_TIMESTAMP}


def has_paid_entry(uid: int) -> bool:
    """True once the player has paid a real entry fee for any match (kept as a flag on the account, so deleting
    old matches never takes it away). Older accounts are recognised by their registrations."""
    fs = db.get_db()
    snap = fs.collection(db.USERS).document(str(uid)).get()
    if snap.exists and (snap.to_dict() or {}).get("paid_entry_at"):
        return True
    regs = fs.collection(db.TOURNAMENT_PLAYERS).where("uid", "==", uid).limit(100).stream()
    return any(int(r.to_dict().get("entry_paid", 0)) > 0 and r.to_dict().get("status") != "refunded" for r in regs)


def _name_key(name: str) -> str:
    import hashlib
    norm = re.sub(r"\s+", "", name).casefold()
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()[:20]


def join(uid: int, tid: str, ff_uid_raw: str | None = None, ff_name_raw: str | None = None) -> dict:
    fs = db.get_db()
    snap = fs.collection(db.TOURNAMENTS).document(tid).get()
    if not snap.exists:
        raise TournamentError("tournament_not_found", 404)
    t = snap.to_dict()
    if GAMES[game_of(t)]["needs_uid"]:
        ff_uid = normalize_digits(str(ff_uid_raw or ""))
        if not FF_UID_RE.match(ff_uid):
            raise TournamentError("invalid_ff_uid")
        ff_name = clean_ff_name(ff_name_raw or "")
    else:                                                     # Ludo: no UID; the player types the Ludo King profile name/ID
        ff_uid, ff_name = None, clean_ff_name(ff_name_raw or "")
    if t["status"] != "upcoming" or datetime.now(timezone.utc) >= t["starts_at"]:
        raise TournamentError("registration_closed", 409)
    entry = int(t.get("entry_cents", 0))
    if entry == 0 and not has_paid_entry(uid):               # free matches (e.g. the Friday one) are for players who have paid before
        raise TournamentError("free_needs_paid_entry", 403)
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
    if entry > 0:
        try:
            from firebase_admin import firestore

            fs.collection(db.USERS).document(str(uid)).update({"paid_entry_at": firestore.SERVER_TIMESTAMP})
        except Exception:                                      # noqa: BLE001
            log.warning("could not flag paid entry for %s", uid)
    notifications.notify(
        uid, "tournament", "টুর্নামেন্টে নিবন্ধন সফল", "Tournament registration confirmed",
        f"আপনি {t['title_bn']}-এ রুম {result['room_no']}, স্লট {result['slot_no']}-এ নিবন্ধিত হয়েছেন। "
        f"ম্যাচ আইডি: {result['match_code']}।",
        f"You are registered for {t['title_en']} in room {result['room_no']}, slot {result['slot_no']}. "
        f"Match ID: {result['match_code']}.", link=f"/tournaments/{tid}")
    label = f"লুডু নাম: {ff_name}" if game_of(t) == "ludo" else f"UID {ff_uid}"
    staff_events.record("join", f"{staff_events.who_uid(uid)} → {t['title_bn']} ({tid}), ম্যাচ {result['match_code']}, {label}",
                        uid=uid, ref=tid, cents=entry, page=f"{game_of(t)}/{tid}")
    return result


def room_for_user(uid: int, tid: str) -> dict:
    """Room details for a registered player. They appear when the team starts the match (status 'live'),
    not at a fixed clock time: the team decides when, and has typed the Room ID beforehand."""
    fs = db.get_db()
    p = fs.collection(db.TOURNAMENT_PLAYERS).document(f"{tid}__{uid}").get()
    if not p.exists:
        raise TournamentError("not_registered", 404)
    reg = p.to_dict()
    t = fs.collection(db.TOURNAMENTS).document(tid).get().to_dict()
    room = fs.collection(db.GAME_ROOMS).document(reg["room_code"]).get().to_dict()
    now = datetime.now(timezone.utc)
    revealed = t["status"] == "live" and reg["status"] == "registered" and bool(room.get("room_id_enc"))
    game = game_of(t)
    out = {"room_no": room["room_no"], "slot_no": reg["slot_no"], "match_code": reg["match_code"],
           "reveal_at": _iso(room["reveal_at"]), "starts_at": _iso(t["starts_at"]), "revealed": revealed,
           "tournament_status": t["status"],
           "game_id": game, "has_password": GAMES[game]["has_password"]}
    if revealed:
        out["room_id"] = unseal(room["room_id_enc"])
        if GAMES[game]["has_password"]:                        # Ludo rooms have no password
            out["room_password"] = unseal(room["room_password_enc"])
    return out


# ───────────── staff operations (permission checks happen in the staff router) ─────────────
def _prepare(data: dict) -> dict:
    """Validates and normalises one tournament's input (shared by single and bulk creation)."""
    game = data.get("game_id", "freefire")
    if game not in GAMES:
        raise TournamentError("invalid_game")
    data = dict(data)
    if game == "ludo":                       # fixed shape: 4 players, ONE room, only the winner is paid
        data["player_count"], data["max_rooms"], data["kill_cents"] = LUDO_PLAYERS, 1, 0
        data["booyah_cents"] = int(data.get("booyah_cents") or data.get("prize_cents", 0))
    pc = data["player_count"]
    if isinstance(pc, bool) or not isinstance(pc, int) or not MIN_PLAYERS <= pc <= MAX_PLAYERS:
        raise TournamentError("invalid_player_count")
    if data["starts_at"] <= datetime.now(timezone.utc) + timedelta(minutes=5):
        raise TournamentError("start_time_too_soon")
    data["game_id"] = game
    return data


def _doc(staff_id: str, data: dict) -> dict:
    from firebase_admin import firestore

    return {
        "game_id": data["game_id"], "title_bn": data["title_bn"], "title_en": data["title_en"],
        "player_count": data["player_count"], "entry_cents": int(data.get("entry_cents", 0)),
        "prize_cents": int(data.get("prize_cents", 0)), "kill_cents": int(data.get("kill_cents", 0)),
        "booyah_cents": int(data.get("booyah_cents", 0)), "rules_bn": data.get("rules_bn", ""),
        "rules_en": data.get("rules_en", ""), "starts_at": data["starts_at"], "status": "upcoming",
        "joined_count": 0, "max_rooms": int(data.get("max_rooms", 25)), "reminder_sent": False,
        "created_by": staff_id, "created_at": firestore.SERVER_TIMESTAMP}


def create_tournament(staff_id: str, data: dict, announce: bool = True) -> str:
    data = _prepare(data)
    tid = f"T{db.next_sequence('tournament'):05d}"
    fs = db.get_db()
    batch = fs.batch()
    batch.set(fs.collection(db.TOURNAMENTS).document(tid), _doc(staff_id, data))
    batch.set(fs.collection(db.GAME_ROOMS).document(f"{tid}-R1"),
              room_doc(tid, 1, data["player_count"], f"M-{tid}-1", data["starts_at"], data["game_id"]))
    batch.commit()
    _cache.clear()
    if announce:
        _announce_new(tid, data)
    return tid


def create_many(staff_id: str, data: dict, count: int, interval_minutes: int) -> dict:
    """Ludo only: creates `count` matches (one reserved ID range + ONE batched write), the first at
    data['starts_at'] and each next one `interval_minutes` later. Players and the channel get ONE summary
    notice, not one per match. All-or-nothing: a bad input creates nothing."""
    if data.get("game_id") != "ludo":
        raise TournamentError("bulk_is_for_ludo_only")
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= LUDO_MAX_BATCH:
        raise TournamentError("invalid_count")
    if isinstance(interval_minutes, bool) or not isinstance(interval_minutes, int) or not 1 <= interval_minutes <= 240:
        raise TournamentError("invalid_interval")
    first = data["starts_at"]
    rows = []
    for n in range(count):
        one = dict(data)
        one["starts_at"] = first + timedelta(minutes=interval_minutes * n)
        one["title_bn"] = f"{data['title_bn']} {_bn_num(n + 1)}"
        one["title_en"] = f"{data['title_en']} {n + 1}"
        rows.append(_prepare(one))                              # validates everything BEFORE anything is written
    fs = db.get_db()
    start = db.reserve_sequence("tournament", count)
    batch = fs.batch()
    ids = []
    for i, row in enumerate(rows):
        tid = f"T{start + i:05d}"
        ids.append(tid)
        batch.set(fs.collection(db.TOURNAMENTS).document(tid), _doc(staff_id, row))
        batch.set(fs.collection(db.GAME_ROOMS).document(f"{tid}-R1"),
                  room_doc(tid, 1, row["player_count"], f"M-{tid}-1", row["starts_at"], row["game_id"]))
    batch.commit()
    _cache.clear()
    _announce_batch(ids, data, count=len(ids), interval_minutes=interval_minutes)
    return {"created": ids, "requested": count, "stopped_because": None}


def _bn_num(n) -> str:
    return str(n).translate(str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯"))


def _announce_batch(ids: list[str], data: dict, count: int, interval_minutes: int) -> None:
    """One summary notice for a whole batch of Ludo matches. Never raises."""
    import threading

    from app.services import channel

    try:
        last = data["starts_at"] + timedelta(minutes=interval_minutes * (count - 1))
        t = {"starts_at": data["starts_at"], "entry_cents": int(data.get("entry_cents", 0)),
             "prize_cents": int(data.get("prize_cents", 0)), "game_id": "ludo"}
        bn, en = channel.ludo_batch_text(t, count, last)
        threading.Thread(target=notifications.broadcast, daemon=True, name=f"announce-{ids[0]}",
                         args=("tournament", "🎲 নতুন লুডু কিং ম্যাচ!", "🎲 New Ludo King matches!", bn, en),
                         kwargs={"link": "/tournaments/ludo"}).start()
        channel.enqueue(f"ludo_batch_{ids[0]}", channel.ludo_batch_post(t, count, last))
    except Exception:                                            # noqa: BLE001
        log.exception("Could not announce Ludo batch %s", ids[:1])


def _announce_new(tid: str, data: dict) -> None:
    """Tells every player (app + bot) about the new tournament and queues a channel post. Never raises."""
    import threading

    from app.services import channel

    try:
        game = data.get("game_id", "freefire")
        t = {"game_id": game, "title_bn": data["title_bn"], "title_en": data["title_en"], "starts_at": data["starts_at"],
             "player_count": data["player_count"], "entry_cents": int(data.get("entry_cents", 0)),
             "prize_cents": int(data.get("prize_cents", 0)), "kill_cents": int(data.get("kill_cents", 0)),
             "booyah_cents": int(data.get("booyah_cents", 0))}
        det = channel.tournament_details(t)
        if game == "ludo":
            bn = (f"{t['title_bn']}\n\n" + "\n".join(det["bn"]) +
                  "\n\n🔐 রুম আইডি ম্যাচ শুরুর ৫ মিনিট আগে অ্যাপে দেখা যাবে (পাসওয়ার্ড লাগে না)। অ্যাপ খুলে জয়েন করুন।")
            en = (f"{t['title_en']}\n\n" + "\n".join(det["en"]) +
                  "\n\n🔐 The Room ID appears in the app 5 minutes before the start (no password). Open the app to join.")
        else:
            bn = (f"{t['title_bn']}\n\n" + "\n".join(det["bn"]) +
                  "\n\n🔐 রুম আইডি ও পাসওয়ার্ড ম্যাচ শুরুর ১৫ মিনিট আগে অ্যাপে দেখা যাবে। অ্যাপ খুলে জয়েন করুন।")
            en = (f"{t['title_en']}\n\n" + "\n".join(det["en"]) +
                  "\n\n🔐 Room ID and password appear in the app 15 minutes before the start. Open the app to join.")
        threading.Thread(target=notifications.broadcast, daemon=True, name=f"announce-{tid}",
                         args=("tournament", "🎲 নতুন লুডু কিং ম্যাচ!" if game == "ludo" else "🔥 নতুন টুর্নামেন্ট!",
                               "🎲 New Ludo King match!" if game == "ludo" else "🔥 New tournament!", bn, en),
                         kwargs={"link": f"/tournaments/{tid}"}).start()
        channel.enqueue(f"tour_new_{tid}", channel.new_tournament_post(t))
    except Exception:                                            # noqa: BLE001
        log.exception("Could not announce tournament %s", tid)


def set_room_credentials(room_code: str, room_id: str, room_password: str = "") -> None:
    """The team can type or change the Room ID (and password) any time after the match is created, until it is
    finished. Players see it only once the match is started. Changing it after the start tells the players."""
    fs = db.get_db()
    ref = fs.collection(db.GAME_ROOMS).document(room_code)
    snap = ref.get()
    if not snap.exists:
        raise TournamentError("room_not_found", 404)
    room = snap.to_dict()
    game = game_of(room)
    t_snap = fs.collection(db.TOURNAMENTS).document(room["tournament_id"]).get()
    status = (t_snap.to_dict() or {}).get("status") if t_snap.exists else None
    if status not in ("upcoming", "live"):
        raise TournamentError("tournament_not_editable", 409)
    room_id, room_password = (room_id or "").strip(), (room_password or "").strip()
    if not 3 <= len(room_id) <= 40:
        raise TournamentError("invalid_credentials")
    if GAMES[game]["has_password"]:
        if not 1 <= len(room_password) <= 40:
            raise TournamentError("invalid_credentials")
    else:
        room_password = ""                                    # Ludo has no password
    ref.update({"room_id_enc": seal(room_id), "room_password_enc": seal(room_password)})
    if status == "live" and room.get("room_id_enc"):          # a correction while players are already inside
        for r in _participants_raw(room["tournament_id"]):
            if r.get("room_code") == room_code and r["status"] == "registered":
                notifications.notify(r["uid"], "match", "রুমের তথ্য বদলেছে", "Room details changed",
                                     "ম্যাচের রুমের তথ্য বদলানো হয়েছে। অ্যাপ খুলে নতুন রুম আইডি দেখুন।",
                                     "The room details were updated. Open the app for the new Room ID.",
                                     link=f"/tournaments/{room['tournament_id']}")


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
    if new_status == "live":                                   # players get the Room ID the moment the match starts
        missing = [r for r in rooms_for_staff(tid) if r["filled"] > 0 and not r["credentials_set"]]
        if missing or (int(t.get("joined_count", 0)) == 0 and not any(r["credentials_set"] for r in rooms_for_staff(tid))):
            raise TournamentError("room_credentials_missing", 409)
    ref.update({"status": new_status, **({"completed_at": datetime.now(timezone.utc)} if new_status == "completed" else {})})
    _cache.clear()
    ludo = game_of(t) == "ludo"
    if new_status == "live":
        if not ludo:                                           # 50 Ludo matches a day: no channel post for each one
            try:
                from app.services import channel

                channel.enqueue(f"live_{tid}", channel.match_live_post(t, int(t.get("joined_count", 0))))
            except Exception:                                  # noqa: BLE001
                log.exception("Channel post for %s failed", tid)
        _notify_participants(tid, "match", "ম্যাচ শুরু হয়েছে", "Match is live",
                             f"{t['title_bn']} শুরু হয়েছে! এখনই অ্যাপ খুলে রুম আইডি" + ("" if ludo else " ও পাসওয়ার্ড") + " কপি করে ম্যাচে জয়েন করুন।",
                             f"{t['title_en']} has started! Open the app now, copy the Room ID" + ("" if ludo else " and password") + " and join the match.")
    elif new_status == "completed" and ludo:
        _notify_participants(tid, "match", "ম্যাচ শেষ", "Match finished",
                             f"{t['title_bn']} শেষ হয়েছে। যিনি প্রথম হয়েছেন তিনি আগামী {PROOF_WINDOW_MINUTES} মিনিটের মধ্যে অ্যাপে জয়ের স্ক্রিনশট জমা দিন, দেরিতে নেওয়া হবে না।",
                             f"{t['title_en']} has finished. The winner must submit the winning screenshot in the app within {PROOF_WINDOW_MINUTES} minutes; late proofs are not accepted.")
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
    """Called by the bot worker every minute. For every match that starts within the next 30 minutes:
      * once, 30 minutes before: a reminder for the TEAM (feed + Admin bot): "this match starts at ..., set the Room ID, press Start";
      * once, 15 minutes (Ludo 5) before: "starting soon" for the joined players (the Room ID itself appears when the team starts the match).
    One single-field range query, so 50 Ludo matches a day cost a handful of reads a minute."""
    fs = db.get_db()
    now = datetime.now(timezone.utc)
    q = (fs.collection(db.TOURNAMENTS).where("starts_at", ">", now - timedelta(minutes=1))
         .where("starts_at", "<=", now + timedelta(minutes=STAFF_REMINDER_MINUTES)).limit(200))
    sent = 0
    for s in q.stream():
        t = s.to_dict()
        if t.get("status") != "upcoming":
            continue
        game = game_of(t)
        mins = max(1, int((t["starts_at"] - now).total_seconds() // 60))
        if not t.get("staff_reminded"):
            s.reference.update({"staff_reminded": True})               # mark first: never remind twice
            rooms = rooms_for_staff(s.id)
            todo = [r for r in rooms if r["filled"] > 0 and not r["credentials_set"]]
            joined = int(t.get("joined_count", 0))
            if joined == 0:
                state = "এখনো কেউ জয়েন করেনি।"
            elif todo:
                state = f"{joined} জন জয়েন করেছে। ⚠️ রুম আইডি এখনো দেননি।"
            else:
                state = f"{joined} জন জয়েন করেছে। রুম আইডি দেওয়া আছে ✔"
            staff_events.record("match_soon", f"{t['title_bn']} ({s.id}) প্রায় {mins} মিনিট পরে শুরু হবে। {state}",
                                ref=s.id, page=f"{game}/{s.id}")
        if not t.get("reminder_sent") and t["starts_at"] <= now + timedelta(minutes=reminder_minutes(game)):
            s.reference.update({"reminder_sent": True})
            sent += _notify_participants(
                s.id, "tournament", "ম্যাচ শুরু হতে চলেছে", "Match starting soon",
                f"{t['title_bn']} আর প্রায় {mins} মিনিট পরে শুরু হবে। টিম ম্যাচ শুরু করলেই অ্যাপে রুম আইডি" + ("" if game == "ludo" else " ও পাসওয়ার্ড") + " দেখা যাবে। অ্যাপ খুলে প্রস্তুত থাকুন।",
                f"{t['title_en']} starts in about {mins} minutes. The Room ID" + ("" if game == "ludo" else " and password") + " appear in the app as soon as the team starts the match. Be ready.")
    return sent


def delete_tournaments(ids: list[str], force: bool = False) -> dict:
    """Removes matches for good: the match, its rooms, registrations and name locks. NOTHING else changes:
    no wallet, ledger, notification or proof record is touched, so no balance goes up or down.
    A match that is still upcoming/live with joined players is refused unless force=True
    (those players paid and would get nothing back: cancel and refund first)."""
    fs = db.get_db()
    deleted, blocked, missing = [], [], []
    for tid in list(dict.fromkeys(ids))[:100]:
        ref = fs.collection(db.TOURNAMENTS).document(tid)
        snap = ref.get()
        if not snap.exists:
            missing.append(tid)
            continue
        t = snap.to_dict()
        regs = _participants_raw(tid)
        active = [r for r in regs if r["status"] == "registered"]
        if t["status"] in ("upcoming", "live") and active and int(t.get("entry_cents", 0)) > 0 and not force:
            blocked.append({"id": tid, "players": len(active)})
            continue
        refs = [fs.collection(db.TOURNAMENT_PLAYERS).document(f"{tid}__{r['uid']}") for r in regs]
        refs += [s_.reference for s_ in fs.collection(db.GAME_ROOMS).where("tournament_id", "==", tid).limit(200).stream()]
        refs += [s_.reference for s_ in fs.collection(db.MATCHES).where("tournament_id", "==", tid).limit(200).stream()]
        refs += [fs.collection("ludo_name_locks").document(f"{tid}__{_name_key(r['ff_name'])}") for r in regs if r.get("ff_name") and game_of(t) == "ludo"]
        refs.append(ref)
        for i in range(0, len(refs), 400):
            batch = fs.batch()
            for r_ in refs[i:i + 400]:
                batch.delete(r_)
            batch.commit()
        deleted.append(tid)
    _cache.clear()
    return {"deleted": deleted, "blocked": blocked, "missing": missing}


def list_all_for_staff(limit: int = 100) -> list[dict]:
    """Every status including cancelled, newest start first."""
    from google.cloud.firestore import Query

    q = (db.get_db().collection(db.TOURNAMENTS).order_by("starts_at", direction=Query.DESCENDING)
         .limit(min(limit, 100)))
    out = []
    for s in q.stream():
        d = s.to_dict()
        out.append({**public_tournament(s.id, d), "cancel_reason": d.get("cancel_reason"),
                    "max_rooms": d.get("max_rooms"), "rules_bn": d.get("rules_bn", ""), "rules_en": d.get("rules_en", "")})
    return out


def rooms_for_staff(tid: str) -> list[dict]:
    q = db.get_db().collection(db.GAME_ROOMS).where("tournament_id", "==", tid).limit(100)
    rooms = [{"room_code": d["room_code"], "room_no": d["room_no"], "match_code": d["match_code"],
              "filled": d["filled"], "capacity": d["capacity"], "status": d["status"],
              "credentials_set": bool(d.get("room_id_enc")), "reveal_at": _iso(d["reveal_at"]),
              "game_id": game_of(d)}
             for d in (s.to_dict() for s in q.stream())]
    rooms.sort(key=lambda r: r["room_no"])
    return rooms


MONEY_FIELDS = ("entry_cents", "prize_cents", "kill_cents", "booyah_cents")


EDIT_TEXT_FIELDS = ("title_bn", "title_en", "rules_bn", "rules_en")


def update_tournament(tid: str, changes: dict) -> dict:
    """Staff edit a match. Allowed ONLY while it is still 'upcoming': once the match is live, finished or
    cancelled nothing can be changed. Players who already joined keep what they paid (entry_paid), so a later
    cancel refunds each of them exactly. Changing the start time moves the room reveal and re-sends the reminder.
    The number of players and rooms can only change while nobody has joined yet (rooms are created at the first join)."""
    ref = db.get_db().collection(db.TOURNAMENTS).document(tid)
    snap = ref.get()
    if not snap.exists:
        raise TournamentError("tournament_not_found", 404)
    t = snap.to_dict()
    if t["status"] != "upcoming":
        raise TournamentError("tournament_not_editable", 409)       # live / completed / cancelled: locked
    game = game_of(t)
    clean: dict = {}
    for k, v in changes.items():
        if v is None:
            continue
        if k in MONEY_FIELDS:
            if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= money.MAX_CENTS:
                raise TournamentError("invalid_amount")
            clean[k] = v
        elif k in EDIT_TEXT_FIELDS:
            if not isinstance(v, str) or len(v) > 4000 or (k.startswith("title") and not 3 <= len(v.strip()) <= 80):
                raise TournamentError("invalid_text")
            clean[k] = v.strip()
        elif k == "starts_at":
            if not isinstance(v, datetime) or v <= datetime.now(timezone.utc) + timedelta(minutes=5):
                raise TournamentError("start_time_too_soon")
            clean[k] = v
        elif k in ("player_count", "max_rooms"):
            if game == "ludo":
                continue                                            # a Ludo match is always 4 players, one room
            if int(t.get("joined_count", 0)) > 0:
                raise TournamentError("players_already_joined", 409)
            lo, hi = (MIN_PLAYERS, MAX_PLAYERS) if k == "player_count" else (1, 100)
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                raise TournamentError("invalid_player_count")
            clean[k] = v
        else:
            raise TournamentError("invalid_field")
    if game == "ludo":
        if "prize_cents" in clean and "booyah_cents" not in clean:
            clean["booyah_cents"] = clean["prize_cents"]            # the winner gets the whole prize
        clean.pop("kill_cents", None)
    if not clean:
        raise TournamentError("nothing_to_change")
    ref.update(clean)
    _cache.clear()
    fs = db.get_db()
    if "player_count" in clean:                                     # nobody has joined yet: room 1 follows the new size
        room1 = fs.collection(db.GAME_ROOMS).document(f"{tid}-R1")
        if room1.get().exists:
            room1.update({"capacity": clean["player_count"]})
    if "starts_at" in clean:
        new_start = clean["starts_at"]
        ref.update({"reminder_sent": False, "staff_reminded": False})
        for r in fs.collection(db.GAME_ROOMS).where("tournament_id", "==", tid).stream():
            r.reference.update({"reveal_at": reveal_time(new_start, game)})
        for m in fs.collection(db.MATCHES).where("tournament_id", "==", tid).stream():
            m.reference.update({"scheduled_at": new_start})
        try:
            from app.services import channel

            title = clean.get("title_bn", t["title_bn"])
            title_en = clean.get("title_en", t["title_en"])
            _notify_participants(
                tid, "tournament", "ম্যাচের সময় বদলেছে", "Match time changed",
                f"{title}-এর নতুন সময়: {channel.bn_date(new_start)}, {channel.bn_time(new_start)} (বাংলাদেশ সময়)।",
                f"New start time of {title_en}: {channel.en_when(new_start)}.")
        except Exception:                                           # noqa: BLE001
            log.exception("Time-change notice for %s failed", tid)
    return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in clean.items()}
