# app/services/plane.py
"""Plane Game engine (virtual coins only, no cash value).

How fairness works
  * Before bets open, the server publishes sha256(server_seed) for the round.
  * The crash point is computed from (server_seed, client_seed, nonce) only (see provably_fair.py).
  * After the round crashes, the seed is revealed so anyone can recompute the result.
  * The crash point and the seed exist only in server memory while a round is running. They are
    never written to the database or sent to any client before the crash, so nobody (including the
    operator reading the database) can see an upcoming result.
  * The multiplier is a pure function of server time since take-off. A cash-out is accepted only
    if the SERVER's clock says the multiplier is still below the crash point.

Free-plan note (Firestore: 20,000 writes/day). Rounds only run while someone is watching, and a
round is stored in the database only if it has at least one bet.

Limitation: in a shared round every player sees the same outcome, so a player cannot choose their
own client seed. The client seed is derived from the previous round's revealed seed, which makes
rounds a verifiable chain.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import time
from collections import deque
from dataclasses import dataclass, field
from decimal import ROUND_FLOOR, Decimal

from app import db
from app.core import provably_fair as pf
from app.services import wallet

log = logging.getLogger("game_arena.plane")

GROWTH = 0.07                 # multiplier = e^(GROWTH * seconds since take-off)
BETTING_SECONDS = 8.0
CRASHED_PAUSE_SECONDS = 4.0
TICK_SECONDS = 0.1
MIN_STAKE = 10
MAX_STAKE = 1000
HOUSE_EDGE_PCT = 1
MAX_CRASH = Decimal("1000.00")
IDLE_AFTER_SECONDS = 60


class PlaneError(Exception):
    def __init__(self, code: str, http: int = 409):
        super().__init__(code)
        self.code, self.http = code, http


# ───────────── pure helpers ─────────────
def multiplier_at(elapsed: float) -> Decimal:
    if elapsed <= 0:
        return Decimal("1.00")
    return Decimal(int(math.exp(GROWTH * elapsed) * 100)) / Decimal(100)


def time_to_reach(mult: Decimal) -> float:
    return math.log(float(mult)) / GROWTH if mult > 1 else 0.0


def payout_for(stake: int, mult: Decimal) -> int:
    return int((Decimal(stake) * mult).to_integral_value(ROUND_FLOOR))


def final_crash(server_seed: str, client_seed: str, nonce: int) -> Decimal:
    return min(pf.crash_point(server_seed, client_seed, nonce, HOUSE_EDGE_PCT), MAX_CRASH)


# ───────────── state ─────────────
@dataclass
class Bet:
    uid: int
    stake: int
    auto: Decimal | None
    cashed_at: Decimal | None = None
    payout: int = 0
    credited: bool = False


@dataclass
class Round:
    code: str
    seed: str
    seed_hash: str
    client_seed: str
    nonce: int
    crash: Decimal
    t_crash: float
    betting_ends: float
    phase: str = "betting"
    started: float | None = None
    bets: dict = field(default_factory=dict)
    pending: set = field(default_factory=set)
    persisted: bool = False


class PlaneEngine:
    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.round: Round | None = None
        self.history: deque = deque(maxlen=30)
        self.clients: set[asyncio.Queue] = set()
        self.last_activity = 0.0
        self.prev_seed = "genesis"
        self._task: asyncio.Task | None = None
        self._retry: list[Round] = []

    # ── lifecycle ──
    async def start(self) -> None:
        await asyncio.to_thread(self._recover)
        self._task = asyncio.create_task(self._run(), name="plane-engine")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    def _recover(self) -> None:
        """After a restart, any bet still 'placed' belongs to a round that died with the process.
        Its seed existed only in memory, so the round cannot be finished: refund it."""
        from google.cloud.firestore import Query

        fs = db.get_db()
        for doc in fs.collection(db.PLANE_BETS).where("status", "==", "placed").limit(500).stream():
            b = doc.to_dict()
            try:
                wallet.apply_tx(b["uid"], "coins", b["stake"], "plane_refund",
                                key=f"plane_void_{b['round_code']}", ref_type="plane_round",
                                ref_id=b["round_code"], note="Round interrupted by a server restart")
                doc.reference.update({"status": "void", "payout": 0})
                log.warning("Voided and refunded bet %s", doc.id)
            except Exception:                                   # noqa: BLE001
                log.exception("Could not refund bet %s", doc.id)
        for doc in fs.collection(db.PLANE_ROUNDS).order_by("nonce", direction=Query.DESCENDING).limit(30).stream():
            d = doc.to_dict()
            if d.get("status") == "crashed" and d.get("server_seed"):
                self.history.append(self._history_entry_from_doc(d))
        if self.history:
            self.prev_seed = "chain:" + self.history[0]["server_seed"]

    @staticmethod
    def _history_entry_from_doc(d: dict) -> dict:
        return {"round_code": d["round_code"], "crash_point": d["crash_point"],
                "server_seed": d["server_seed"], "server_seed_hash": d["server_seed_hash"],
                "client_seed": d["client_seed"], "nonce": d["nonce"]}

    # ── clients (WebSocket) ──
    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        self.clients.add(q)
        self.last_activity = time.time()
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self.clients.discard(q)

    def client_count(self) -> int:
        return len(self.clients)

    def _emit(self, event: dict) -> None:
        for q in list(self.clients):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                self.clients.discard(q)        # a stuck client is dropped; it will reconnect

    def _audience(self) -> bool:
        return bool(self.clients) or time.time() - self.last_activity < IDLE_AFTER_SECONDS

    # ── public view ──
    def snapshot(self) -> dict:
        base = {"server_time_ms": int(time.time() * 1000), "growth": GROWTH,
                "min_stake": MIN_STAKE, "max_stake": MAX_STAKE,
                "history": list(self.history)}
        r = self.round
        if r is None:
            return {**base, "phase": "idle"}
        snap = {**base, "phase": r.phase, "round_code": r.code, "server_seed_hash": r.seed_hash,
                "client_seed": r.client_seed, "nonce": r.nonce,
                "betting_ends_ms": int(r.betting_ends * 1000),
                "started_ms": int(r.started * 1000) if r.started else None,
                "players": len(r.bets), "total_stake": sum(b.stake for b in r.bets.values())}
        if r.phase == "crashed":                  # only after the crash is the result public
            snap["crash_point"] = float(r.crash)
            snap["server_seed"] = r.seed
        return snap

    def mine(self, uid: int) -> dict | None:
        r = self.round
        b = r.bets.get(uid) if r else None
        if not b:
            return None
        return {"round_code": r.code, "stake": b.stake,
                "auto_cashout": float(b.auto) if b.auto else None,
                "cashed_at": float(b.cashed_at) if b.cashed_at else None, "payout": b.payout}

    # ── round loop ──
    def _new_round(self) -> Round:
        seed = pf.new_server_seed()
        nonce = int(time.time() * 1000)
        client_seed = hashlib.sha256(self.prev_seed.encode()).hexdigest()[:32]
        crash = final_crash(seed, client_seed, nonce)
        return Round(code=f"R{nonce}", seed=seed, seed_hash=pf.commit(seed), client_seed=client_seed,
                     nonce=nonce, crash=crash, t_crash=time_to_reach(crash),
                     betting_ends=time.time() + BETTING_SECONDS)

    async def _run(self) -> None:
        while True:
            try:
                if not self._audience():
                    await asyncio.sleep(1.0)
                    continue
                await self._play_round()
            except asyncio.CancelledError:
                raise
            except Exception:                                    # noqa: BLE001
                log.exception("Plane loop error")
                await asyncio.sleep(2.0)

    async def _play_round(self) -> None:
        r = self._new_round()
        async with self.lock:
            self.round = r
        self._emit({"type": "betting", **self.snapshot()})
        await asyncio.sleep(max(0.0, r.betting_ends - time.time()))

        async with self.lock:
            r.phase = "flying"
            r.started = time.time()
        self._emit({"type": "flying", **self.snapshot()})

        while time.time() - r.started < r.t_crash:
            await self._auto_cashouts(r, multiplier_at(time.time() - r.started))
            await asyncio.sleep(TICK_SECONDS)

        async with self.lock:
            r.phase = "crashed"
        self.prev_seed = "chain:" + r.seed
        entry = {"round_code": r.code, "crash_point": float(r.crash), "server_seed": r.seed,
                 "server_seed_hash": r.seed_hash, "client_seed": r.client_seed, "nonce": r.nonce}
        self.history.appendleft(entry)
        self._emit({"type": "crash", **self.snapshot()})
        await self._settle(r)
        await asyncio.sleep(CRASHED_PAUSE_SECONDS)

    async def _auto_cashouts(self, r: Round, mult: Decimal) -> None:
        due: list[Bet] = []
        async with self.lock:
            for b in r.bets.values():
                if (b.auto is not None and b.cashed_at is None and b.auto <= mult
                        and b.auto < r.crash):
                    b.cashed_at, b.payout = b.auto, payout_for(b.stake, b.auto)
                    due.append(b)
        for b in due:
            await self._credit(r, b)
            self._emit({"type": "cashout", "round_code": r.code, "multiplier": float(b.cashed_at)})

    # ── settlement ──
    async def _settle(self, r: Round) -> None:
        pending, self._retry = self._retry + ([r] if r.bets else []), []
        for rnd in pending:
            try:
                await asyncio.to_thread(self._settle_sync, rnd)
            except Exception:                                    # noqa: BLE001
                log.exception("Settlement failed for %s; will retry next round", rnd.code)
                self._retry.append(rnd)

    def _settle_sync(self, r: Round) -> None:
        from firebase_admin import firestore

        fs = db.get_db()
        failed = False
        for b in r.bets.values():
            if b.cashed_at is not None and not b.credited:
                try:
                    self._credit_sync(r, b)
                except Exception:                                # noqa: BLE001
                    log.exception("Credit failed for uid=%s round=%s", b.uid, r.code)
                    failed = True
        ops = []
        for b in r.bets.values():
            ref = fs.collection(db.PLANE_BETS).document(f"{r.code}__{b.uid}")
            if b.cashed_at is not None:
                ops.append((ref, {"status": "won", "cashout_at": float(b.cashed_at), "payout": b.payout}))
            else:
                ops.append((ref, {"status": "lost", "payout": 0}))
        ops.append((fs.collection(db.PLANE_ROUNDS).document(r.code),
                    {"status": "crashed", "server_seed": r.seed, "crash_point": float(r.crash),
                     "ended_at": firestore.SERVER_TIMESTAMP}))
        for i in range(0, len(ops), 400):
            batch = fs.batch()
            for ref, data in ops[i:i + 400]:
                batch.update(ref, data)
            batch.commit()
        if failed:
            raise RuntimeError("some credits failed")

    def _credit_sync(self, r: Round, b: Bet) -> None:
        wallet.apply_tx(b.uid, "coins", b.payout, "plane_win", key=f"plane_win_{r.code}",
                        ref_type="plane_round", ref_id=r.code)
        b.credited = True

    async def _credit(self, r: Round, b: Bet) -> None:
        try:
            await asyncio.to_thread(self._credit_sync, r, b)
        except Exception:                                        # noqa: BLE001
            log.exception("Immediate credit failed; settlement will retry (uid=%s)", b.uid)

    # ── player actions ──
    def _debit_and_record(self, r: Round, uid: int, stake: int, auto: Decimal | None) -> None:
        from firebase_admin import firestore

        res = wallet.apply_tx(uid, "coins", -stake, "plane_bet", key=f"plane_bet_{r.code}",
                              ref_type="plane_round", ref_id=r.code)
        if not res.applied:
            raise PlaneError("already_bet")
        try:
            fs = db.get_db()
            if not r.persisted:
                fs.collection(db.PLANE_ROUNDS).document(r.code).set({
                    "round_code": r.code, "server_seed_hash": r.seed_hash,
                    "client_seed": r.client_seed, "nonce": r.nonce, "status": "betting",
                    "created_at": firestore.SERVER_TIMESTAMP}, merge=True)
                r.persisted = True
            fs.collection(db.PLANE_BETS).document(f"{r.code}__{uid}").set({
                "round_code": r.code, "uid": uid, "stake": stake,
                "auto_cashout": float(auto) if auto else None, "status": "placed", "payout": 0,
                "created_at": firestore.SERVER_TIMESTAMP})
        except Exception:                                        # noqa: BLE001
            log.exception("Could not record bet; refunding")
            wallet.apply_tx(uid, "coins", stake, "plane_refund", key=f"plane_betfail_{r.code}",
                            ref_type="plane_round", ref_id=r.code)
            raise PlaneError("server_busy", 503) from None

    def _void_bet(self, r: Round, uid: int, stake: int) -> None:
        wallet.apply_tx(uid, "coins", stake, "plane_refund", key=f"plane_void_{r.code}",
                        ref_type="plane_round", ref_id=r.code, note="Betting closed")
        try:
            db.get_db().collection(db.PLANE_BETS).document(f"{r.code}__{uid}").update(
                {"status": "void", "payout": 0})
        except Exception:                                        # noqa: BLE001
            log.exception("Could not mark bet void")

    async def place_bet(self, uid: int, stake: int, auto: Decimal | None) -> dict:
        if isinstance(stake, bool) or not isinstance(stake, int) or not MIN_STAKE <= stake <= MAX_STAKE:
            raise PlaneError("invalid_stake", 400)
        if auto is not None and not Decimal("1.01") <= auto <= MAX_CRASH:
            raise PlaneError("invalid_auto_cashout", 400)
        self.last_activity = time.time()
        async with self.lock:
            r = self.round
            if r is None or r.phase != "betting" or time.time() >= r.betting_ends:
                raise PlaneError("betting_closed")
            if uid in r.bets or uid in r.pending:
                raise PlaneError("already_bet")
            r.pending.add(uid)
        try:
            await asyncio.to_thread(self._debit_and_record, r, uid, stake, auto)
        except BaseException:
            async with self.lock:
                r.pending.discard(uid)
            raise
        async with self.lock:
            r.pending.discard(uid)
            accepted = r.phase == "betting" and time.time() < r.betting_ends
            if accepted:
                r.bets[uid] = Bet(uid=uid, stake=stake, auto=auto)
        if not accepted:                       # betting closed while the debit was in flight
            await asyncio.to_thread(self._void_bet, r, uid, stake)
            raise PlaneError("betting_closed")
        self._emit({"type": "players", "round_code": r.code, "players": len(r.bets)})
        return {"round_code": r.code, "stake": stake}

    async def cashout(self, uid: int) -> dict:
        self.last_activity = time.time()
        async with self.lock:
            r = self.round
            if r is None or r.phase != "flying" or r.started is None:
                raise PlaneError("not_flying")
            b = r.bets.get(uid)
            if b is None:
                raise PlaneError("no_bet")
            if b.cashed_at is not None:
                raise PlaneError("already_cashed")
            elapsed = time.time() - r.started
            mult = multiplier_at(elapsed)
            if elapsed >= r.t_crash or mult >= r.crash:       # the server clock decides
                raise PlaneError("too_late")
            b.cashed_at, b.payout = mult, payout_for(b.stake, mult)
        await self._credit(r, b)
        self._emit({"type": "cashout", "round_code": r.code, "multiplier": float(mult)})
        return {"round_code": r.code, "multiplier": float(mult), "payout": b.payout,
                "credited": b.credited}

    # ── history ──
    def my_bets(self, uid: int, limit: int = 30) -> list[dict]:
        from google.cloud.firestore import Query

        q = (db.get_db().collection(db.PLANE_BETS).where("uid", "==", uid)
             .order_by("created_at", direction=Query.DESCENDING).limit(min(limit, 50)))
        out = []
        for doc in q.stream():
            d = doc.to_dict()
            ts = d.get("created_at")
            out.append({"round_code": d["round_code"], "stake": d["stake"], "status": d["status"],
                        "cashout_at": d.get("cashout_at"), "payout": d.get("payout", 0),
                        "created_at": ts.isoformat() if hasattr(ts, "isoformat") else None})
        return out

    def verify(self, round_code: str) -> dict | None:
        entry = next((h for h in self.history if h["round_code"] == round_code), None)
        if entry is None:
            snap = db.get_db().collection(db.PLANE_ROUNDS).document(round_code).get()
            d = snap.to_dict() if snap.exists else None
            if not d or d.get("status") != "crashed":
                return None
            entry = self._history_entry_from_doc(d)
        raw = pf.crash_point(entry["server_seed"], entry["client_seed"], entry["nonce"], HOUSE_EDGE_PCT)
        return {**entry, "hash_matches": pf.commit(entry["server_seed"]) == entry["server_seed_hash"],
                "recomputed_crash": float(min(raw, MAX_CRASH)), "raw_crash": float(raw),
                "formula": "crash = min(HMAC_SHA256(server_seed, client_seed:nonce) -> 52-bit h; "
                           "1.00 if h % 100 == 0 else floor(100*(2^52-0)/(2^52-h))/100, 1000.00)"}


engine = PlaneEngine()
