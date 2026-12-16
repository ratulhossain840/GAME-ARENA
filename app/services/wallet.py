# app/services/wallet.py
"""Wallet (one balance in USD cents). Every balance change goes through apply_tx(), which runs inside a single
Firestore transaction that (1) reads the wallet and the ledger entry for the idempotency key,
(2) rejects a replay or an overdraft, (3) writes the new balance and an append-only ledger row.

Firestore retries a transaction when a document it read was modified concurrently, so two
simultaneous debits can never both spend the same money.

Deposits and withdrawals are reviewed by staff (see services/payments.py).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from dataclasses import dataclass

from app import db

BUCKETS = ("balance",)      # ONE balance, in integer US-dollar cents (see app/core/money.py)
_KEY_RE = re.compile(r"^[A-Za-z0-9:_\-\.]{8,100}$")


class WalletError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class TxResult:
    applied: bool          # False => idempotent replay, nothing changed
    balance_after: int
    tx_id: str


def ledger_id(uid: int, key: str) -> str:
    return f"{uid}__{key}"


def plan_tx(current: int, amount: int, existing: dict | None) -> tuple[bool, int]:
    """Pure decision function (unit-testable without Firestore).
    Returns (should_write, new_balance). Raises WalletError on invalid input."""
    if not isinstance(amount, int) or isinstance(amount, bool) or amount == 0:
        raise WalletError("invalid_amount")
    if existing is not None:
        return False, int(existing["balance_after"])
    new_balance = current + amount
    if new_balance < 0:
        raise WalletError("insufficient_balance")
    return True, new_balance


def create_wallet_tx(tx, uid: int) -> None:
    """Call inside the registration transaction so a user never exists without a wallet."""
    ref = db.get_db().collection(db.WALLETS).document(str(uid))
    tx.set(ref, {"balance": 0})


def apply_tx(uid: int, bucket: str, amount: int, kind: str, key: str,
             ref_type: str | None = None, ref_id: str | None = None,
             note: str | None = None, staff_id: str | None = None) -> TxResult:
    if bucket not in BUCKETS:
        raise WalletError("invalid_bucket")
    if not _KEY_RE.match(key or ""):
        raise WalletError("invalid_idempotency_key")

    from firebase_admin import firestore

    fs = db.get_db()
    wallet_ref = fs.collection(db.WALLETS).document(str(uid))
    ledger_ref = fs.collection(db.LEDGER).document(ledger_id(uid, key))

    @firestore.transactional
    def _run(tx) -> TxResult:
        wallet = wallet_ref.get(transaction=tx)
        if not wallet.exists:
            raise WalletError("wallet_not_found")
        existing = ledger_ref.get(transaction=tx)
        current = int(wallet.to_dict().get(bucket, 0))
        write, new_balance = plan_tx(current, amount, existing.to_dict() if existing.exists else None)
        if not write:
            return TxResult(False, new_balance, ledger_ref.id)
        tx.update(wallet_ref, {bucket: new_balance, "updated_at": firestore.SERVER_TIMESTAMP})
        tx.set(ledger_ref, {
            "uid": uid, "bucket": bucket, "amount": amount, "balance_after": new_balance,
            "kind": kind, "ref_type": ref_type, "ref_id": ref_id, "note": note,
            "staff_id": staff_id, "idempotency_key": key,
            "created_at": firestore.SERVER_TIMESTAMP,
        })
        return TxResult(True, new_balance, ledger_ref.id)

    return _run(fs.transaction())


def get_balances(uid: int) -> dict:
    snap = db.get_db().collection(db.WALLETS).document(str(uid)).get()
    if not snap.exists:
        raise WalletError("wallet_not_found")
    d = snap.to_dict()
    return {b: int(d.get(b, 0)) for b in BUCKETS}


def list_history(uid: int, limit: int = 50, before=None) -> list[dict]:
    """Newest first. No composite index needed."""

    # Equality filter only (no composite index needed); newest first is sorted here.
    docs = list(db.get_db().collection(db.LEDGER).where("uid", "==", uid).limit(2000).stream())
    rows = [(d.to_dict(), d.id) for d in docs]
    rows.sort(key=lambda r: r[0].get("created_at") or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    if before is not None:
        rows = [r for r in rows if r[0].get("created_at") and r[0]["created_at"] < before]
    out = []
    for d, doc_id in rows[:min(limit, 100)]:
        d["id"] = doc_id
        d.pop("staff_id", None)          # never expose staff identity to players
        d.pop("idempotency_key", None)
        out.append(d)
    return out
