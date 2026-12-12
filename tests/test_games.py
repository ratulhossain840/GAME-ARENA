import asyncio
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.core import provably_fair as pf
from app.services import plane, trading


# ───────────── Plane: pure helpers ─────────────
def test_multiplier_curve():
    assert plane.multiplier_at(0) == Decimal("1.00")
    assert plane.multiplier_at(-5) == Decimal("1.00")
    m10 = plane.multiplier_at(10)
    assert Decimal("2.00") <= m10 <= Decimal("2.02")           # e^0.7 = 2.0138
    assert plane.multiplier_at(20) > m10


def test_time_and_multiplier_are_consistent():
    for crash in ("1.50", "2.00", "10.00", "250.00"):
        t = plane.time_to_reach(Decimal(crash))
        assert plane.multiplier_at(t - 0.02) < Decimal(crash)   # still flying just before the crash time
        assert plane.multiplier_at(t + 0.02) >= Decimal(crash)


def test_payout_rounds_down_never_up():
    assert plane.payout_for(100, Decimal("1.34")) == 134
    assert plane.payout_for(10, Decimal("1.99")) == 19
    assert plane.payout_for(999, Decimal("1.01")) == 1008


def test_crash_is_capped_and_verifiable():
    seed = "ab" * 32
    c = plane.final_crash(seed, "cs", 5)
    assert Decimal("1.00") <= c <= plane.MAX_CRASH
    assert c == min(pf.crash_point(seed, "cs", 5, plane.HOUSE_EDGE_PCT), plane.MAX_CRASH)


# ───────────── Plane: engine with the database stubbed out ─────────────
class StubEngine(plane.PlaneEngine):
    def __init__(self):
        super().__init__()
        self.debits, self.voids, self.credits, self.settled = [], [], [], []
        self.debit_delay = 0.0

    def _debit_and_record(self, r, uid, stake, auto):
        import time
        time.sleep(self.debit_delay)
        self.debits.append((uid, stake))

    def _void_bet(self, r, uid, stake):
        self.voids.append((uid, stake))

    def _credit_sync(self, r, b):
        self.credits.append((b.uid, b.payout))
        b.credited = True

    def _settle_sync(self, r):
        self.settled.append(r.code)


@pytest.fixture
def fast(monkeypatch):
    monkeypatch.setattr(plane, "GROWTH", 1.0)
    monkeypatch.setattr(plane, "BETTING_SECONDS", 0.4)
    monkeypatch.setattr(plane, "CRASHED_PAUSE_SECONDS", 0.2)
    monkeypatch.setattr(plane, "TICK_SECONDS", 0.02)
    monkeypatch.setattr(plane, "final_crash", lambda *a: Decimal("5.00"))   # t_crash = ln 5 = 1.6 s


async def _until(engine, phase, timeout=5.0):
    end = asyncio.get_event_loop().time() + timeout
    while engine.round is None or engine.round.phase != phase:
        assert asyncio.get_event_loop().time() < end, f"never reached {phase}"
        await asyncio.sleep(0.01)


def test_full_round_bet_cashout_and_loss(fast):
    async def scenario():
        e = StubEngine()
        e.last_activity = asyncio.get_event_loop().time() + 1e9 * 0 + __import__("time").time()
        e._task = asyncio.create_task(e._run())
        await _until(e, "betting")
        await e.place_bet(1, 100, None)
        await e.place_bet(2, 50, None)
        with pytest.raises(plane.PlaneError, match="already_bet"):
            await e.place_bet(1, 100, None)
        with pytest.raises(plane.PlaneError, match="not_flying"):
            await e.cashout(1)                                   # cannot cash out before take-off
        await _until(e, "flying")
        with pytest.raises(plane.PlaneError, match="betting_closed"):
            await e.place_bet(3, 10, None)
        snap = e.snapshot()
        assert "crash_point" not in snap and "server_seed" not in snap     # nothing leaks mid-flight
        await asyncio.sleep(0.3)
        res = await e.cashout(1)
        assert 1.2 <= res["multiplier"] < 5.0 and res["payout"] >= 120
        with pytest.raises(plane.PlaneError, match="already_cashed"):
            await e.cashout(1)
        with pytest.raises(plane.PlaneError, match="no_bet"):
            await e.cashout(99)
        await _until(e, "crashed")
        with pytest.raises(plane.PlaneError, match="not_flying"):
            await e.cashout(2)                                   # too late: the plane is gone
        snap = e.snapshot()
        assert snap["crash_point"] == 5.0 and len(snap["server_seed"]) == 64
        assert pf.commit(snap["server_seed"]) == snap["server_seed_hash"]
        await asyncio.sleep(0.05)
        assert e.credits == [(1, res["payout"])]                 # the loser was never credited
        assert e.settled and e.history[0]["crash_point"] == 5.0
        await e.stop()
    asyncio.run(scenario())


def test_auto_cashout_triggers_at_target(fast):
    async def scenario():
        e = StubEngine()
        e.last_activity = __import__("time").time()
        e._task = asyncio.create_task(e._run())
        await _until(e, "betting")
        await e.place_bet(7, 200, Decimal("1.50"))
        await e.place_bet(8, 200, Decimal("9.00"))               # target above the crash point
        await _until(e, "crashed")
        await asyncio.sleep(0.05)
        assert e.credits == [(7, 300)]
        await e.stop()
    asyncio.run(scenario())


def test_duplicate_requests_only_one_bet(fast):
    async def scenario():
        e = StubEngine()
        e.debit_delay = 0.05
        e.last_activity = __import__("time").time()
        e._task = asyncio.create_task(e._run())
        await _until(e, "betting")
        results = await asyncio.gather(*[e.place_bet(5, 100, None) for _ in range(40)],
                                       return_exceptions=True)
        ok = [r for r in results if isinstance(r, dict)]
        assert len(ok) == 1 and len(e.debits) == 1
        await e.stop()
    asyncio.run(scenario())


def test_bet_that_finishes_after_betting_closed_is_refunded(fast):
    async def scenario():
        e = StubEngine()
        e.debit_delay = 0.6                                       # slower than the betting window
        e.last_activity = __import__("time").time()
        e._task = asyncio.create_task(e._run())
        await _until(e, "betting")
        with pytest.raises(plane.PlaneError, match="betting_closed"):
            await e.place_bet(9, 100, None)
        assert e.voids == [(9, 100)]                              # coins returned, never in the round
        assert not e.round.bets
        await e.stop()
    asyncio.run(scenario())


def test_invalid_input_rejected(fast):
    async def scenario():
        e = StubEngine()
        for bad in (9, 1001, 0, -50, True, 10.5, "100"):
            with pytest.raises(plane.PlaneError):
                await e.place_bet(1, bad, None)
        with pytest.raises(plane.PlaneError):
            await e.place_bet(1, 100, Decimal("1.00"))
    asyncio.run(scenario())


# ───────────── Trading ─────────────
def test_path_shape_and_range():
    p = trading.make_path(random.Random(1), entry=1500.0)
    assert len(p) == trading.SESSION_SECONDS + 1 and p[0] == 1500.0
    assert all(x > 0 for x in p)


def test_decide_rules():
    assert trading.decide("buy", 100, 101) == "win"
    assert trading.decide("buy", 100, 99) == "loss"
    assert trading.decide("sell", 100, 99) == "win"
    assert trading.decide("sell", 100, 101) == "loss"
    assert trading.decide("buy", 100, 100) == "draw" == trading.decide("sell", 100, 100)


def test_payouts_65_percent():
    assert trading.payout_for(100, "win") == 165
    assert trading.payout_for(1000, "win") == 1650
    assert trading.payout_for(333, "win") == 333 + 216            # 65% of 333 = 216.45 -> rounds down
    assert trading.payout_for(500, "draw") == 500
    assert trading.payout_for(500, "loss") == 0


def test_future_prices_are_hidden_until_their_second():
    path = list(range(61))
    assert trading.revealed_ticks(path, 0) == [0]
    assert trading.revealed_ticks(path, 4.9) == [0, 1, 2, 3, 4]
    assert len(trading.revealed_ticks(path, 999)) == 61
    t0 = datetime.now(timezone.utc) - timedelta(seconds=10)
    d = {"side": "buy", "stake": 100, "entry_price": 0, "path": path, "status": "open",
         "opened_at": t0, "closes_at": t0 + timedelta(seconds=60)}
    view = trading.public_trade("x" * 20, d)
    assert len(view["ticks"]) == 11 and "result" not in view and "path" not in view
    assert 49 <= view["seconds_left"] <= 50


def test_fair_odds_roughly_even():
    rng = random.Random(7)
    wins = sum(trading.decide("buy", p[0], p[-1]) == "win" for p in (trading.make_path(rng) for _ in range(3000)))
    assert 0.44 < wins / 3000 < 0.52                              # symmetric walk, a few ties
