# app/services/payments.py
"""Manual deposits and withdrawals (bKash, Nagad, USDT BEP20). Nothing here moves real money by itself.

DEPOSIT   player pays the team's number/address, then submits the transaction ID (+ optional screenshot).
          Management checks the real payment and presses Approve (balance is credited) or Reject.
WITHDRAW  the amount is taken from the balance at once (held). Management sends the money by hand and
          presses Paid (with the payout reference) or Reject (the held amount is returned).

Safety rules enforced here: a transaction ID can be used once; every balance change has an idempotency
key so a double click can never credit or refund twice; amounts are integer cents (app/core/money.py).
USDT is treated as exactly 1 USD. Taka is converted at the fixed 130 BDT per USD, rounded DOWN.
"""
from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timezone

from app import db
from app.core import money
from app.services import images, notifications, staff_events, wallet
from app.services.tournaments import normalize_digits

log = logging.getLogger("game_arena.payments")

METHODS = {
    "bkash": {"label": "bKash", "unit": "BDT", "kind": "mobile"},
    "nagad": {"label": "Nagad", "unit": "BDT", "kind": "mobile"},
    "usdt_bep20": {"label": "USDT (BEP20)", "unit": "USDT", "kind": "evm"},
}
MAX_PENDING_DEPOSITS = 3
MAX_PENDING_WITHDRAWALS = 2

_MOBILE = re.compile(r"^01[3-9][0-9]{8}$")
_EVM_ADDR = re.compile(r"^0x[0-9a-fA-F]{40}$")
_EVM_TX = re.compile(r"^0x[0-9a-fA-F]{64}$")
_MOBILE_TX = re.compile(r"^[A-Z0-9]{6,20}$")


class PaymentError(Exception):
    def __init__(self, code: str, http: int = 400):
        super().__init__(code)
        self.code, self.http = code, http


# ───────────── pure validation ─────────────
def method_info(method: str) -> dict:
    if method not in METHODS:
        raise PaymentError("unsupported_method")
    return METHODS[method]


def normalize_account(method: str, raw: str) -> str:
    kind = method_info(method)["kind"]
    s = normalize_digits(str(raw or "")).strip().replace(" ", "").replace("-", "")
    if kind == "mobile":
        if s.startswith("+88"):
            s = s[3:]
        elif s.startswith("88") and len(s) == 13:
            s = s[2:]
        if not _MOBILE.match(s):
            raise PaymentError("invalid_account")
        return s
    if not _EVM_ADDR.match(s):
        raise PaymentError("invalid_account")
    return s.lower()


def normalize_txn(method: str, raw: str) -> str:
    kind = method_info(method)["kind"]
    s = normalize_digits(str(raw or "")).strip().replace(" ", "")
    if kind == "mobile":
        s = s.upper()
        if not _MOBILE_TX.match(s):
            raise PaymentError("invalid_txn_id")
        return s
    if not _EVM_TX.match(s):
        raise PaymentError("invalid_txn_id")
    return s.lower()


def amount_to_cents(method: str, raw) -> int:
    """What the player typed (taka or USDT) -> cents to credit. Rounded down."""
    text = normalize_digits(str(raw or "")).strip()
    try:
        cents = money.parse_bdt_to_cents(text) if method_info(method)["unit"] == "BDT" else money.parse_usd(text)
    except money.MoneyError as e:
        raise PaymentError(str(e)) from None
    if cents <= 0:
        raise PaymentError("invalid_amount")
    return cents


def check_limits(cents: int, lo: int, hi: int) -> None:
    if cents < lo:
        raise PaymentError("amount_below_minimum")
    if hi and cents > hi:
        raise PaymentError("amount_above_maximum")


# ───────────── configuration (edited by management) ─────────────
DEFAULT_METHOD_CFG = {"deposit_enabled": False, "withdraw_enabled": False, "deposit_account": "",
                      "min_deposit_cents": 100, "max_deposit_cents": 100_000,
                      "min_withdraw_cents": 200, "max_withdraw_cents": 100_000, "note": ""}
_cfg_cache: tuple[float, dict] | None = None


def _clean_cfg(raw: dict | None) -> dict:
    raw = raw or {}
    out = {}
    for m in METHODS:
        c = {**DEFAULT_METHOD_CFG, **(raw.get(m) or {})}
        for k in ("min_deposit_cents", "max_deposit_cents", "min_withdraw_cents", "max_withdraw_cents"):
            v = c[k]
            c[k] = v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= money.MAX_CENTS else DEFAULT_METHOD_CFG[k]
        c["deposit_enabled"], c["withdraw_enabled"] = bool(c["deposit_enabled"]), bool(c["withdraw_enabled"])
        c["deposit_account"] = str(c["deposit_account"])[:120]
        c["note"] = str(c["note"])[:300]
        out[m] = c
    return out


def get_config() -> dict:
    global _cfg_cache
    if _cfg_cache and _cfg_cache[0] > time.monotonic():
        return _cfg_cache[1]
    snap = db.get_db().collection(db.SYSTEM_SETTINGS).document("payments").get()
    cfg = _clean_cfg((snap.to_dict() or {}).get("value") if snap.exists else None)
    _cfg_cache = (time.monotonic() + 15, cfg)
    return cfg


def set_config(method: str, changes: dict, staff_id: str) -> dict:
    global _cfg_cache
    from firebase_admin import firestore

    method_info(method)
    allowed = set(DEFAULT_METHOD_CFG)
    if not changes or set(changes) - allowed:
        raise PaymentError("invalid_setting")
    cfg = get_config()
    merged = {**cfg, method: {**cfg[method], **changes}}
    if merged[method]["deposit_enabled"] and not merged[method]["deposit_account"].strip():
        raise PaymentError("deposit_account_required")
    merged = _clean_cfg(merged)
    db.get_db().collection(db.SYSTEM_SETTINGS).document("payments").set(
        {"value": merged, "updated_by": staff_id, "updated_at": firestore.SERVER_TIMESTAMP})
    _cfg_cache = None
    return merged[method]


def public_config() -> dict:
    """What a player may see: only methods that are switched on, and the account to pay."""
    cfg = get_config()
    out = []
    for m, info in METHODS.items():
        c = cfg[m]
        if not (c["deposit_enabled"] or c["withdraw_enabled"]):
            continue
        out.append({"method": m, "label": info["label"], "unit": info["unit"],
                    "deposit_enabled": c["deposit_enabled"] and bool(c["deposit_account"]),
                    "withdraw_enabled": c["withdraw_enabled"],
                    "deposit_account": c["deposit_account"] if c["deposit_enabled"] else "",
                    "min_deposit_cents": c["min_deposit_cents"], "max_deposit_cents": c["max_deposit_cents"],
                    "min_withdraw_cents": c["min_withdraw_cents"], "max_withdraw_cents": c["max_withdraw_cents"],
                    "note": c["note"]})
    return {"methods": out, "bdt_per_usd": money.BDT_PER_USD, "usdt_per_usd": 1}


# ───────────── views ─────────────
def _iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


def mask_account(a: str) -> str:
    return a if len(a) <= 8 else a[:4] + "…" + a[-4:]


def public_deposit(d: dict) -> dict:
    return {"id": d["id"], "method": d["method"], "amount_input": d["amount_input"], "cents": d["cents"],
            "credited_cents": d.get("credited_cents", 0), "status": d["status"], "txn_id": d["txn_id"],
            "reject_reason": d.get("reject_reason"), "created_at": _iso(d.get("created_at"))}


def public_withdrawal(d: dict) -> dict:
    return {"id": d["id"], "method": d["method"], "account": mask_account(d["account"]), "cents": d["cents"],
            "status": d["status"], "payout_ref": d.get("payout_ref"), "reject_reason": d.get("reject_reason"),
            "created_at": _iso(d.get("created_at"))}


def _mine(coll: str, uid: int, limit: int = 50) -> list[dict]:
    q = db.get_db().collection(coll).where("uid", "==", uid).limit(limit)
    rows = [{**s.to_dict(), "id": s.id} for s in q.stream()]
    rows.sort(key=lambda r: _iso(r.get("created_at")) or "", reverse=True)
    return rows


def my_deposits(uid: int) -> list[dict]:
    return [public_deposit(r) for r in _mine(db.DEPOSITS, uid)]


def my_withdrawals(uid: int) -> list[dict]:
    return [public_withdrawal(r) for r in _mine(db.WITHDRAWALS, uid)]


def _pending_count(coll: str, uid: int) -> int:
    q = db.get_db().collection(coll).where("uid", "==", uid).where("status", "==", "pending").limit(10)
    return sum(1 for _ in q.stream())


def _amount_text(method: str, cents: int, raw) -> str:
    """BDT methods show the taka the player typed; USDT shows dollars."""
    if METHODS[method]["unit"] == "BDT":
        return f"৳{normalize_digits(str(raw)).strip()} (≈{money.format_usd(cents)})"
    return money.format_usd(cents)


# ───────────── player: deposit ─────────────
def create_deposit(uid: int, method: str, amount_raw: str, txn_raw: str, sender_raw: str | None,
                   image: bytes | None) -> dict:
    from firebase_admin import firestore

    method_info(method)
    cfg = get_config()[method]
    if not cfg["deposit_enabled"] or not cfg["deposit_account"]:
        raise PaymentError("method_unavailable", 409)
    cents = amount_to_cents(method, amount_raw)
    check_limits(cents, cfg["min_deposit_cents"], cfg["max_deposit_cents"])
    txn = normalize_txn(method, txn_raw)
    sender = normalize_account(method, sender_raw) if sender_raw and sender_raw.strip() else None
    if _pending_count(db.DEPOSITS, uid) >= MAX_PENDING_DEPOSITS:
        raise PaymentError("too_many_pending", 429)

    shot = None
    if image:
        try:
            shot = images.upload_to_imgbb(images.clean_image(image), "ga-deposit")
        except images.ImageError as e:
            raise PaymentError(e.code, 502 if e.code == "image_upload_failed" else 400) from None

    fs = db.get_db()
    code = f"D{db.next_sequence('deposit'):06d}"
    lock = fs.collection(db.PAYMENT_TXN_LOCKS).document(f"{method}__{txn}")
    ref = fs.collection(db.DEPOSITS).document(code)
    doc = {"uid": uid, "method": method, "amount_input": normalize_digits(str(amount_raw)).strip(), "cents": cents,
           "txn_id": txn, "sender": sender, "status": "pending", "credited_cents": 0, "credit_status": None,
           "screenshot_url": shot["url"] if shot else None, "screenshot_thumb": shot["thumb_url"] if shot else None,
           "reject_reason": None, "reviewed_by": None, "created_at": firestore.SERVER_TIMESTAMP}

    @firestore.transactional
    def _tx(tx):
        if lock.get(transaction=tx).exists:
            raise PaymentError("txn_already_used", 409)
        tx.set(lock, {"deposit_id": code, "uid": uid, "at": firestore.SERVER_TIMESTAMP})
        tx.set(ref, doc)

    _tx(fs.transaction())
    staff_events.record("deposit_request", f"{staff_events.who_uid(uid)} — {METHODS[method]['label']} দিয়ে {_amount_text(method, cents, amount_raw)} ডিপোজিট চেয়েছে ({code})",
                        uid=uid, ref=code, cents=cents)
    return {"id": code, "status": "pending", "cents": cents}


# ───────────── player: withdrawal ─────────────
def create_withdrawal(uid: int, method: str, amount_usd_raw: str, account_raw: str) -> dict:
    from firebase_admin import firestore

    method_info(method)
    cfg = get_config()[method]
    if not cfg["withdraw_enabled"]:
        raise PaymentError("method_unavailable", 409)
    try:
        cents = money.parse_usd(normalize_digits(str(amount_usd_raw)).strip())
    except money.MoneyError as e:
        raise PaymentError(str(e)) from None
    check_limits(cents, cfg["min_withdraw_cents"], cfg["max_withdraw_cents"])
    if cents <= 0:
        raise PaymentError("invalid_amount")
    account = normalize_account(method, account_raw)
    if _pending_count(db.WITHDRAWALS, uid) >= MAX_PENDING_WITHDRAWALS:
        raise PaymentError("too_many_pending", 429)

    fs = db.get_db()
    code = f"W{db.next_sequence('withdrawal'):06d}"
    wallet.apply_tx(uid, "balance", -cents, "withdraw_hold", key=f"wd_hold_{code}",
                    ref_type="withdrawal", ref_id=code)          # raises insufficient_balance
    try:
        fs.collection(db.WITHDRAWALS).document(code).set({
            "uid": uid, "method": method, "account": account, "cents": cents, "status": "pending",
            "payout_ref": None, "reject_reason": None, "refund_status": None, "reviewed_by": None,
            "created_at": firestore.SERVER_TIMESTAMP})
    except Exception:                                            # noqa: BLE001
        try:
            wallet.apply_tx(uid, "balance", cents, "withdraw_refund", key=f"wd_holdfail_{code}",
                            ref_type="withdrawal", ref_id=code, note="Request could not be saved")
        except Exception:                                        # noqa: BLE001
            log.critical("WITHDRAW HOLD REFUND FAILED uid=%s code=%s cents=%s", uid, code, cents, exc_info=True)
        raise
    staff_events.record("withdraw_request", f"{staff_events.who_uid(uid)} — {METHODS[method]['label']} এ {money.format_usd(cents)} উইথড্র চেয়েছে ({code})",
                        uid=uid, ref=code, cents=cents)
    return {"id": code, "status": "pending", "cents": cents}


# ───────────── staff ─────────────
def list_for_staff(kind: str, status: str, limit: int = 200) -> list[dict]:
    coll = db.DEPOSITS if kind == "deposits" else db.WITHDRAWALS
    fs = db.get_db()
    docs = list(fs.collection(coll).where("status", "==", status).limit(limit).stream())
    rows = [{**d.to_dict(), "id": d.id} for d in docs]
    users = {s.id: s.to_dict() for s in fs.get_all(
        [fs.collection(db.USERS).document(str(r["uid"])) for r in rows]) if s.exists} if rows else {}
    out = []
    for r in rows:
        u = users.get(str(r["uid"]), {})
        r["created_at"] = _iso(r.get("created_at"))
        r["bdt"] = str(money.cents_to_bdt(r["cents"]))
        r["player"] = {"uid": r["uid"], "player_id": u.get("player_id"), "name": u.get("first_name"),
                       "username": u.get("username"), "status": u.get("status")}
        for k in ("reviewed_at",):
            r[k] = _iso(r.get(k))
        out.append(r)
    out.sort(key=lambda r: r["created_at"] or "")
    return out


def approve_deposit(dep_id: str, staff_id: str, credit_cents: int | None) -> dict:
    from firebase_admin import firestore

    if credit_cents is not None and (isinstance(credit_cents, bool) or not 0 < credit_cents <= money.MAX_CENTS):
        raise PaymentError("invalid_amount")
    fs = db.get_db()
    ref = fs.collection(db.DEPOSITS).document(dep_id)

    @firestore.transactional
    def _tx(tx):
        s = ref.get(transaction=tx)
        if not s.exists:
            raise PaymentError("deposit_not_found", 404)
        d = s.to_dict()
        if d["status"] == "approved":                       # second click: only retry an unpaid credit
            return d, False
        if d["status"] != "pending":
            raise PaymentError("deposit_not_pending", 409)
        credited = credit_cents if credit_cents is not None else d["cents"]
        upd = {"status": "approved", "credited_cents": credited, "credit_status": "pending_credit",
               "reviewed_by": staff_id, "reviewed_at": firestore.SERVER_TIMESTAMP, "reject_reason": None}
        tx.update(ref, upd)
        return {**d, **upd}, True

    d, fresh = _tx(fs.transaction())
    credited_now = False
    if d.get("credit_status") == "pending_credit":
        try:
            wallet.apply_tx(d["uid"], "balance", d["credited_cents"], "deposit", key=f"deposit_{dep_id}",
                            ref_type="deposit", ref_id=dep_id, staff_id=staff_id)
            ref.update({"credit_status": "credited"})
            credited_now = True
        except Exception:                                    # noqa: BLE001
            log.exception("Deposit credit failed for %s; press Approve again to retry", dep_id)
            raise PaymentError("credit_failed_retry", 502) from None
    if fresh or credited_now:
        notifications.notify(
            d["uid"], "wallet", "ডিপোজিট অনুমোদিত", "Deposit approved",
            f"আপনার ডিপোজিট অনুমোদিত হয়েছে। ব্যালেন্সে {money.format_usd(d['credited_cents'])} যোগ হয়েছে।",
            f"Your deposit was approved. {money.format_usd(d['credited_cents'])} was added to your balance.",
            link="/wallet")
        staff_events.record("deposit_approved", f"{staff_events.who_uid(d['uid'])} এর {money.format_usd(d['credited_cents'])} ডিপোজিট অ্যাপ্রুভ হয়েছে ({dep_id})",
                            uid=d["uid"], ref=dep_id, cents=d["credited_cents"])
    return {"id": dep_id, "status": "approved", "credited_cents": d["credited_cents"]}


def reject_deposit(dep_id: str, staff_id: str, reason: str) -> dict:
    from firebase_admin import firestore

    reason = (reason or "").strip()
    if not 3 <= len(reason) <= 300:
        raise PaymentError("rejection_reason_required")
    fs = db.get_db()
    ref = fs.collection(db.DEPOSITS).document(dep_id)

    @firestore.transactional
    def _tx(tx):
        s = ref.get(transaction=tx)
        if not s.exists:
            raise PaymentError("deposit_not_found", 404)
        d = s.to_dict()
        if d["status"] != "pending":
            raise PaymentError("deposit_not_pending", 409)
        tx.update(ref, {"status": "rejected", "reject_reason": reason, "reviewed_by": staff_id,
                        "reviewed_at": firestore.SERVER_TIMESTAMP})
        # release the transaction ID so the player can submit a corrected request
        tx.delete(fs.collection(db.PAYMENT_TXN_LOCKS).document(f"{d['method']}__{d['txn_id']}"))
        return d

    d = _tx(fs.transaction())
    notifications.notify(
        d["uid"], "wallet", "ডিপোজিট গৃহীত হয়নি", "Deposit not accepted",
        f"আপনার ডিপোজিট গৃহীত হয়নি। কারণ: {reason}। সঠিক তথ্যসহ আবার জমা দিতে পারেন।",
        f"Your deposit was not accepted. Reason: {reason}. You can submit it again with correct details.",
        link="/wallet")
    return {"id": dep_id, "status": "rejected"}


def mark_withdrawal_paid(wd_id: str, staff_id: str, payout_ref: str) -> dict:
    from firebase_admin import firestore

    payout_ref = (payout_ref or "").strip()
    if not 4 <= len(payout_ref) <= 120:
        raise PaymentError("payout_reference_required")
    fs = db.get_db()
    ref = fs.collection(db.WITHDRAWALS).document(wd_id)

    @firestore.transactional
    def _tx(tx):
        s = ref.get(transaction=tx)
        if not s.exists:
            raise PaymentError("withdrawal_not_found", 404)
        d = s.to_dict()
        if d["status"] != "pending":
            raise PaymentError("withdrawal_not_pending", 409)
        tx.update(ref, {"status": "paid", "payout_ref": payout_ref, "reviewed_by": staff_id,
                        "reviewed_at": firestore.SERVER_TIMESTAMP})
        return d

    d = _tx(fs.transaction())
    notifications.notify(
        d["uid"], "wallet", "উইথড্র সম্পন্ন", "Withdrawal sent",
        f"আপনার {money.format_usd(d['cents'])} উইথড্র পাঠানো হয়েছে।",
        f"Your withdrawal of {money.format_usd(d['cents'])} has been sent.", link="/wallet")
    try:
        from app.services import channel

        u = fs.collection(db.USERS).document(str(d["uid"])).get().to_dict() or {}
        channel.enqueue(f"wd_{wd_id}", channel.withdraw_post(
            u.get("first_name") or "Player", u.get("player_id") or "", int(d["cents"]), d.get("method", "")))
    except Exception:                                            # noqa: BLE001
        log.exception("Channel post for withdrawal %s failed", wd_id)
    staff_events.record("withdraw_paid", f"{staff_events.who_uid(d['uid'])} কে {money.format_usd(d['cents'])} পাঠানো হয়েছে ({wd_id})",
                        uid=d["uid"], ref=wd_id, cents=d["cents"])
    return {"id": wd_id, "status": "paid"}


def reject_withdrawal(wd_id: str, staff_id: str, reason: str) -> dict:
    from firebase_admin import firestore

    reason = (reason or "").strip()
    if not 3 <= len(reason) <= 300:
        raise PaymentError("rejection_reason_required")
    fs = db.get_db()
    ref = fs.collection(db.WITHDRAWALS).document(wd_id)

    @firestore.transactional
    def _tx(tx):
        s = ref.get(transaction=tx)
        if not s.exists:
            raise PaymentError("withdrawal_not_found", 404)
        d = s.to_dict()
        if d["status"] == "rejected":                       # second click: retry an unpaid refund
            return d, False
        if d["status"] != "pending":
            raise PaymentError("withdrawal_not_pending", 409)
        tx.update(ref, {"status": "rejected", "reject_reason": reason, "refund_status": "pending_refund",
                        "reviewed_by": staff_id, "reviewed_at": firestore.SERVER_TIMESTAMP})
        return {**d, "refund_status": "pending_refund"}, True

    d, fresh = _tx(fs.transaction())
    refunded_now = False
    if d.get("refund_status") == "pending_refund":
        try:
            wallet.apply_tx(d["uid"], "balance", d["cents"], "withdraw_refund", key=f"wd_refund_{wd_id}",
                            ref_type="withdrawal", ref_id=wd_id, staff_id=staff_id, note="Withdrawal rejected")
            ref.update({"refund_status": "refunded"})
            refunded_now = True
        except Exception:                                    # noqa: BLE001
            log.exception("Withdrawal refund failed for %s; press Reject again to retry", wd_id)
            raise PaymentError("refund_failed_retry", 502) from None
    if fresh or refunded_now:
        notifications.notify(
            d["uid"], "wallet", "উইথড্র গৃহীত হয়নি", "Withdrawal not accepted",
            f"আপনার উইথড্র গৃহীত হয়নি। কারণ: {reason}। {money.format_usd(d['cents'])} ব্যালেন্সে ফেরত গেছে।",
            f"Your withdrawal was not accepted. Reason: {reason}. {money.format_usd(d['cents'])} was returned to your balance.",
            link="/wallet")
    return {"id": wd_id, "status": "rejected"}
