# app/services/trading.py
"""Trading Challenge: an EDUCATIONAL DEMO. Nothing here touches a market or real money.

A one-minute session:
  1. The player picks Buy or Sell and a virtual stake (100-1000 coins). The stake is debited.
  2. The server generates the whole 60-second price path on its own and keeps it hidden. The client
     only ever receives the points whose time has already passed, so the future cannot be read.
  3. After 60 seconds: Buy wins if the last price is above the entry, Sell wins if it is below.
     A tie returns the stake. A win returns the stake plus a 65% demo reward.
"""
from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone

from app import db
from app.services import wallet

log = logging.getLogger("game_arena.trading")

MIN_STAKE = 100
MAX_STAKE = 1000
SESSION_SECONDS = 60
REWARD_PCT = 65
MAX_OPEN = 3
STEP_SIGMA = 0.0004            # relative price change per second

DISCLOSURE = {
    "bn": "ট্রেডিং চ্যালেঞ্জ একটি শিক্ষামূলক ডেমো সিমুলেটর। এখানে কোনো আসল ট্রেডিং, বিনিয়োগ বা অর্থ লেনদেন হয় না। "
          "চার্টের দাম কৃত্রিমভাবে তৈরি এবং সব কয়েন ভার্চুয়াল ও নগদ টাকায় রূপান্তরযোগ্য নয়।",
    "en": "Trading Challenge is an educational demo simulator. No real trading, investment or money "
          "transaction takes place. Chart prices are artificially generated and all coins are virtual "
          "and cannot be exchanged for cash.",
}


class TradingError(Exception):
    def __init__(self, code: str, http: int = 400):
        super().__init__(code)
        self.code, self.http = code, http


# ───────────── pure logic ─────────────
def make_path(rng=None, entry: float | None = None) -> list[float]:
    rng = rng or secrets.SystemRandom()
    price = round(entry if entry is not None else rng.uniform(900, 2000), 2)
    path = [price]
    for _ in range(SESSION_SECONDS):
        price = max(1.0, round(price * (1 + rng.gauss(0, STEP_SIGMA)), 2))
        path.append(price)
    return path


def decide(side: str, entry: float, exit_price: float) -> str:
    if exit_price == entry:
        return "draw"
    went_up = exit_price > entry
    return "win" if (went_up and side == "buy") or (not went_up and side == "sell") else "loss"


def payout_for(stake: int, result: str) -> int:
    if result == "win":
        return stake + stake * REWARD_PCT // 100
    return stake if result == "draw" else 0


def revealed_ticks(path: list[float], elapsed: float) -> list[float]:
    return path[: max(1, min(len(path), int(elapsed) + 1))]


def _iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


def public_trade(trade_id: str, d: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    settled = d["status"] == "settled"
    elapsed = (now - d["opened_at"]).total_seconds()
    out = {
        "id": trade_id, "side": d["side"], "stake": d["stake"], "entry_price": d["entry_price"],
        "status": d["status"], "opened_at": _iso(d["opened_at"]), "closes_at": _iso(d["closes_at"]),
        "seconds_left": 0 if settled else max(0, round(SESSION_SECONDS - elapsed, 1)),
        "ticks": d["path"] if settled else revealed_ticks(d["path"], elapsed),
        "reward_pct": REWARD_PCT,
    }
    if settled:
        out.update({"result": d["result"], "exit_price": d["exit_price"], "payout": d["payout"]})
    return out


# ───────────── Firestore operations (blocking; call from a threadpool) ─────────────
def open_trade(uid: int, side: str, stake: int) -> dict:
    if side not in ("buy", "sell"):
        raise TradingError("invalid_side")
    if isinstance(stake, bool) or not isinstance(stake, int) or not MIN_STAKE <= stake <= MAX_STAKE:
        raise TradingError("invalid_stake")
    fs = db.get_db()
    open_now = (fs.collection(db.DEMO_TRADES).where("uid", "==", uid)
                .where("status", "==", "open").count().get()[0][0].value)
    if open_now >= MAX_OPEN:
        raise TradingError("too_many_open_trades", 429)

    ref = fs.collection(db.DEMO_TRADES).document()
    wallet.apply_tx(uid, "coins", -stake, "trade_open", key=f"trade_open_{ref.id}",
                    ref_type="demo_trade", ref_id=ref.id)
    path = make_path()
    opened = datetime.now(timezone.utc)
    doc = {"uid": uid, "side": side, "stake": stake, "entry_price": path[0], "path": path,
           "status": "open", "opened_at": opened, "closes_at": opened + timedelta(seconds=SESSION_SECONDS)}
    try:
        ref.set(doc)
    except Exception:                                            # noqa: BLE001
        log.exception("Could not save trade; refunding")
        wallet.apply_tx(uid, "coins", stake, "trade_refund", key=f"trade_fail_{ref.id}",
                        ref_type="demo_trade", ref_id=ref.id)
        raise TradingError("server_busy", 503) from None
    return public_trade(ref.id, doc)


def _settle_if_due(ref, d: dict) -> dict:
    """Idempotent. The wallet key makes a double settle credit exactly once."""
    from firebase_admin import firestore

    if d["status"] == "settled" or datetime.now(timezone.utc) < d["closes_at"]:
        return d
    exit_price = d["path"][-1]
    result = decide(d["side"], d["entry_price"], exit_price)
    pay = payout_for(d["stake"], result)
    if pay > 0:
        wallet.apply_tx(d["uid"], "coins", pay, f"trade_{result}", key=f"trade_settle_{ref.id}",
                        ref_type="demo_trade", ref_id=ref.id)
    upd = {"status": "settled", "result": result, "exit_price": exit_price, "payout": pay,
           "settled_at": firestore.SERVER_TIMESTAMP}
    ref.update(upd)
    return {**d, **upd}


def get_trade(uid: int, trade_id: str) -> dict:
    ref = db.get_db().collection(db.DEMO_TRADES).document(trade_id)
    snap = ref.get()
    if not snap.exists or snap.to_dict().get("uid") != uid:      # same answer for 'missing' / 'not yours'
        raise TradingError("trade_not_found", 404)
    return public_trade(trade_id, _settle_if_due(ref, snap.to_dict()))


def open_trades(uid: int) -> list[dict]:
    """Also settles finished sessions, so closing the app mid-trade never loses a payout."""
    q = (db.get_db().collection(db.DEMO_TRADES).where("uid", "==", uid)
         .where("status", "==", "open").limit(10))
    return [public_trade(s.id, _settle_if_due(s.reference, s.to_dict())) for s in q.stream()]


def history(uid: int, limit: int = 30) -> list[dict]:
    from google.cloud.firestore import Query

    q = (db.get_db().collection(db.DEMO_TRADES).where("uid", "==", uid)
         .where("status", "==", "settled").order_by("opened_at", direction=Query.DESCENDING)
         .limit(min(limit, 50)))
    items = []
    for s in q.stream():
        d = s.to_dict()
        items.append({"id": s.id, "side": d["side"], "stake": d["stake"],
                      "entry_price": d["entry_price"], "exit_price": d["exit_price"],
                      "result": d["result"], "payout": d["payout"], "opened_at": _iso(d["opened_at"])})
    return items
