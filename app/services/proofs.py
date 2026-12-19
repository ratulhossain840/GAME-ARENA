# app/services/proofs.py
"""Match result screenshots and manual review.

Nothing is rewarded automatically. A screenshot only creates a PENDING proof; points are granted
when a staff member approves it, using the kills/Booyah the staff member confirmed.

Safeguards: only registered players of that exact match can submit, only after the match starts
(and within 72 hours), the image is re-encoded and EXIF-stripped, the same picture can never be
used twice anywhere on the platform (sha256 lock), and every decision is kept in the proof's history.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from app import db
from app.core import money
from app.services import images, notifications, staff_events, wallet

log = logging.getLogger("game_arena.proofs")

RESULT_TYPES = ("booyah", "top5", "participated")
SUBMIT_WINDOW_HOURS = 3        # safety cap after the start when staff never mark the match finished
PROOF_WINDOW_MINUTES = 20      # after the match is marked finished
MAX_KILLS = 60


class ProofError(Exception):
    def __init__(self, code: str, http: int = 400):
        super().__init__(code)
        self.code, self.http = code, http


# ───────────── pure logic ─────────────
def plan_submit(*, result_type: str, kills, match: dict | None, tournament: dict | None,
                player: dict | None, existing: dict | None, now: datetime) -> None:
    if result_type not in RESULT_TYPES:
        raise ProofError("invalid_result_type")
    if (tournament or {}).get("game_id") == "ludo" and (result_type != "booyah" or kills != 0):
        raise ProofError("invalid_result_type")                  # Ludo: only the winner sends one screenshot
    if isinstance(kills, bool) or not isinstance(kills, int) or not 0 <= kills <= MAX_KILLS:
        raise ProofError("invalid_kills")
    if match is None or tournament is None:
        raise ProofError("match_not_found", 404)
    if player is None or player.get("match_code") != match["match_code"] or player.get("status") != "registered":
        raise ProofError("not_a_participant", 403)            # same answer whatever the reason
    if tournament["status"] not in ("live", "completed"):
        raise ProofError("match_not_started", 409)
    done = tournament.get("completed_at")
    deadline = (done + timedelta(minutes=PROOF_WINDOW_MINUTES)) if done else tournament["starts_at"] + timedelta(hours=SUBMIT_WINDOW_HOURS)
    if now > deadline:
        raise ProofError("submission_window_closed", 409)
    if existing is not None and existing.get("status") != "rejected":
        raise ProofError("already_submitted", 409)


def compute_reward(tournament: dict, kills: int, booyah: bool) -> int:
    return kills * int(tournament.get("kill_cents", 0)) + (
        int(tournament.get("booyah_cents", 0)) if booyah else 0)


def _iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


def public_proof(pid: str, d: dict) -> dict:
    """What the player may see. Never includes hashes, delete links or staff identity."""
    return {"id": pid, "match_code": d["match_code"], "result_type": d["result_type"],
            "kills": d["kills"], "booyah": d["booyah"], "status": d["status"],
            "reject_reason": d.get("reject_reason"), "reward_cents": d.get("reward_cents", 0),
            "thumb_url": d.get("thumb_url"), "submitted_at": _iso(d.get("submitted_at"))}


# ───────────── player ─────────────
def submit(uid: int, match_code: str, result_type: str, kills: int, raw_image: bytes) -> dict:
    from firebase_admin import firestore

    fs = db.get_db()
    m = fs.collection(db.MATCHES).document(match_code).get()
    match = m.to_dict() if m.exists else None
    tour = None
    player = None
    if match:
        t = fs.collection(db.TOURNAMENTS).document(match["tournament_id"]).get()
        tour = t.to_dict() if t.exists else None
        p = fs.collection(db.TOURNAMENT_PLAYERS).document(f"{match['tournament_id']}__{uid}").get()
        player = p.to_dict() if p.exists else None
    pid = f"{match_code}__{uid}"
    pref = fs.collection(db.MATCH_PROOFS).document(pid)
    old = pref.get()
    existing = old.to_dict() if old.exists else None
    plan_submit(result_type=result_type, kills=kills, match=match, tournament=tour, player=player,
                existing=existing, now=datetime.now(timezone.utc))

    try:
        clean = images.clean_image(raw_image)
    except images.ImageError as e:
        raise ProofError(e.code) from None
    hash_ref = fs.collection(db.PROOF_HASHES).document(clean.sha256)
    if hash_ref.get().exists:                                  # cheap check before the upload
        raise ProofError("duplicate_image", 409)
    try:
        up = images.upload_to_imgbb(clean, "ga-proof")
    except images.ImageError as e:
        raise ProofError(e.code, 502 if e.code == "image_upload_failed" else 400) from None

    user = fs.collection(db.USERS).document(str(uid)).get().to_dict()
    history = list(existing.get("history", [])) if existing else []
    history.append({"at": datetime.now(timezone.utc), "action": "submitted", "by": "player"})
    doc = {
        "match_code": match_code, "tournament_id": match["tournament_id"], "uid": uid,
        "game_id": (tour or {}).get("game_id", "freefire"),
        "player_id": user["player_id"], "ff_uid": player.get("ff_uid"), "ff_name": player.get("ff_name"),
        "result_type": result_type, "kills": kills, "booyah": result_type == "booyah",
        "image_url": up["url"], "thumb_url": up["thumb_url"], "delete_url": up.get("delete_url"),
        "sha256": clean.sha256, "status": "pending", "reject_reason": None, "reviewed_by": None,
        "reviewed_at": None, "reward_cents": 0, "reward_status": None, "history": history,
        "submitted_at": firestore.SERVER_TIMESTAMP,
    }

    @firestore.transactional
    def _tx(tx):
        if hash_ref.get(transaction=tx).exists:
            raise ProofError("duplicate_image", 409)
        cur = pref.get(transaction=tx)
        if cur.exists and cur.to_dict().get("status") != "rejected":
            raise ProofError("already_submitted", 409)
        tx.set(hash_ref, {"proof_id": pid, "uid": uid, "at": firestore.SERVER_TIMESTAMP})
        tx.set(pref, doc)

    _tx(fs.transaction())
    staff_events.record("proof", f"{staff_events.who_uid(uid)} ম্যাচ {match_code} এর রেজাল্ট প্রুফ জমা দিয়েছে",
                        uid=uid, ref=pid)
    return public_proof(pid, {**doc, "submitted_at": None})


def mine(uid: int) -> list[dict]:
    q = db.get_db().collection(db.MATCH_PROOFS).where("uid", "==", uid).limit(50)
    items = [public_proof(s.id, s.to_dict()) for s in q.stream()]
    items.sort(key=lambda x: x["submitted_at"] or "", reverse=True)
    return items


# ───────────── staff (permission checks happen in the staff router) ─────────────
def list_for_review(status: str = "pending", limit: int = 50) -> list[dict]:
    from google.cloud.firestore import Query

    if status not in ("pending", "approved", "rejected"):
        raise ProofError("invalid_status")
    snaps = list(db.get_db().collection(db.MATCH_PROOFS).where("status", "==", status).limit(500).stream())
    snaps.sort(key=lambda s: s.to_dict().get("submitted_at") or datetime.min.replace(tzinfo=timezone.utc))
    out = []
    for s in snaps[:min(limit, 100)]:
        d = s.to_dict()
        d.pop("sha256", None)
        d.pop("delete_url", None)
        d["id"] = s.id
        d["submitted_at"] = _iso(d.get("submitted_at"))
        d["reviewed_at"] = _iso(d.get("reviewed_at"))
        d["history"] = [{**h, "at": _iso(h.get("at"))} for h in d.get("history", [])]
        out.append(d)
    return out


def review(proof_id: str, staff_id: str, decision: str, reason: str | None = None,
           verified_kills: int | None = None, verified_booyah: bool | None = None) -> dict:
    from firebase_admin import firestore

    if decision not in ("approve", "reject", "reopen"):
        raise ProofError("invalid_decision")
    reason = (reason or "").strip()
    if decision == "reject" and not 3 <= len(reason) <= 300:
        raise ProofError("rejection_reason_required")
    if verified_kills is not None and (isinstance(verified_kills, bool) or not 0 <= verified_kills <= MAX_KILLS):
        raise ProofError("invalid_kills")

    fs = db.get_db()
    pref = fs.collection(db.MATCH_PROOFS).document(proof_id)

    @firestore.transactional
    def _tx(tx):
        s = pref.get(transaction=tx)
        if not s.exists:
            raise ProofError("proof_not_found", 404)
        p = s.to_dict()
        now = datetime.now(timezone.utc)
        hist = list(p.get("history", []))
        if decision == "approve":
            if p["status"] == "approved":                     # re-click: only retry an unpaid reward
                return p, False
            if p["status"] != "pending":
                raise ProofError("proof_not_pending", 409)
            tref = fs.collection(db.TOURNAMENTS).document(p["tournament_id"])
            t = tref.get(transaction=tx).to_dict()
            ludo = t.get("game_id") == "ludo"
            kills = p["kills"] if verified_kills is None else verified_kills
            booyah = p["booyah"] if verified_booyah is None else verified_booyah
            if ludo:
                kills, booyah = 0, True                        # Ludo: approving means "this player won"
                prev = t.get("winner_uid")
                if prev is not None and prev != p["uid"]:
                    raise ProofError("winner_already_paid", 409)   # only ONE winner is paid per match
            points = compute_reward(t, kills, booyah)
            hist.append({"at": now, "action": "approved", "by": staff_id,
                         "kills": kills, "booyah": booyah, "points": points})
            upd = {"status": "approved", "kills": kills, "booyah": booyah, "reward_cents": points,
                   "reward_status": "pending_credit" if points > 0 else "none",
                   "reviewed_by": staff_id, "reviewed_at": now, "reject_reason": None, "history": hist}
        elif decision == "reject":
            if p["status"] != "pending":
                raise ProofError("proof_not_pending", 409)
            hist.append({"at": now, "action": "rejected", "by": staff_id, "reason": reason})
            upd = {"status": "rejected", "reject_reason": reason, "reviewed_by": staff_id,
                   "reviewed_at": now, "history": hist}
        else:                                                  # reopen: only rejected proofs, never paid ones
            if p["status"] != "rejected":
                raise ProofError("proof_not_rejected", 409)
            hist.append({"at": now, "action": "reopened", "by": staff_id})
            upd = {"status": "pending", "reject_reason": None, "history": hist}
        tx.update(pref, upd)
        if decision == "approve" and t.get("game_id") == "ludo":
            tx.update(tref, {"winner_uid": p["uid"]})
        return {**p, **upd}, True

    p, fresh = _tx(fs.transaction())
    credited_now = False
    if p["status"] == "approved" and p.get("reward_status") == "pending_credit":
        _credit_reward(pref, proof_id, p)
        credited_now = True
    if (decision == "approve" and (fresh or credited_now)) or (decision == "reject" and fresh):
        _notify_decision(p, decision)             # exactly once, even if staff click twice
        if decision == "approve":
            _post_winner(proof_id, p)
    return {"id": proof_id, "status": p["status"], "reward_cents": p.get("reward_cents", 0)}


def _post_winner(proof_id: str, p: dict) -> None:
    """Channel post for a verified Booyah. Name, entry fee, kills and reward only; never private data."""
    try:
        from app.services import channel

        if not p.get("booyah"):
            return
        fs = db.get_db()
        t = fs.collection(db.TOURNAMENTS).document(p["tournament_id"]).get().to_dict() or {}
        pl = fs.collection(db.TOURNAMENT_PLAYERS).document(f"{p['tournament_id']}__{p['uid']}").get().to_dict() or {}
        if t.get("game_id") == "ludo":
            channel.enqueue(f"win_{proof_id}", channel.ludo_winner_post(
                t, pl.get("ff_name") or "Player", int(pl.get("entry_paid", 0)), int(p.get("reward_cents", 0))))
            return
        channel.enqueue(f"win_{proof_id}", channel.winner_post(
            t, pl.get("ff_name") or "Player", int(pl.get("entry_paid", 0)), int(p.get("kills", 0)), int(p.get("reward_cents", 0))))
    except Exception:                                            # noqa: BLE001
        log.exception("Winner post failed for %s", proof_id)


def _credit_reward(pref, proof_id: str, p: dict) -> None:
    try:
        res = wallet.apply_tx(p["uid"], "balance", p["reward_cents"], "ff_reward",
                              key=f"ff_reward_{p['match_code']}", ref_type="proof", ref_id=proof_id)
        db.get_db().collection(db.REWARDS).document(f"proof__{proof_id}__{p['uid']}").set({
            "user_id": p["uid"], "source": "proof", "source_id": proof_id,
            "cents": p["reward_cents"], "tx_id": res.tx_id})
        pref.update({"reward_status": "credited"})
    except Exception:                                          # noqa: BLE001
        log.exception("Reward credit failed for %s; staff can press approve again to retry", proof_id)
        raise ProofError("reward_credit_failed_retry", 502) from None


def _notify_decision(p: dict, decision: str) -> None:
    if decision == "approve":
        notifications.notify(
            p["uid"], "match", "রেজাল্ট অনুমোদিত", "Result approved",
            f"ম্যাচ {p['match_code']}-এর রেজাল্ট অনুমোদিত হয়েছে। পুরস্কার: {money.format_usd(p['reward_cents'])}।",
            f"Your result for match {p['match_code']} was approved. Reward: {money.format_usd(p['reward_cents'])}.")
    else:
        notifications.notify(
            p["uid"], "match", "রেজাল্ট গৃহীত হয়নি", "Result not accepted",
            f"ম্যাচ {p['match_code']}-এর স্ক্রিনশট গৃহীত হয়নি। কারণ: {p['reject_reason']}। সঠিক স্ক্রিনশট আবার জমা দিতে পারেন।",
            f"Your screenshot for match {p['match_code']} was not accepted. Reason: {p['reject_reason']}. "
            f"You can submit a correct screenshot again.")
