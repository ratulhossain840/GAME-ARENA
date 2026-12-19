# tests/test_join_flow.py
"""End-to-end join flow against the in-memory Firestore stand-in (catches runtime errors the pure tests cannot)."""
from datetime import datetime, timedelta, timezone

import pytest

from app import db
from app.services import tournaments as T
import fakefs

START = datetime.now(timezone.utc) + timedelta(hours=1)


@pytest.fixture
def env(monkeypatch):
    fs = fakefs.install(monkeypatch, T)
    sent = []
    monkeypatch.setattr(T.notifications, "notify", lambda *a, **k: sent.append(a))
    for uid in (1, 2, 3, 4, 5):
        fs.data.setdefault(db.USERS, {})[str(uid)] = {"uid": uid, "first_name": f"U{uid}", "player_id": f"GA10000{uid}"}
        fs.data.setdefault(db.WALLETS, {})[str(uid)] = {"balance": 1000}
    return fs, sent


def mk(fs, tid, **kw):
    base = {"game_id": "freefire", "title_bn": "ম্যাচ", "title_en": "Match", "status": "upcoming", "starts_at": START,
            "player_count": 2, "joined_count": 0, "max_rooms": 2, "entry_cents": 100, "prize_cents": 0,
            "kill_cents": 0, "booyah_cents": 0}
    fs.data.setdefault(db.TOURNAMENTS, {})[tid] = {**base, **kw}


def bal(fs, uid):
    return fs.data[db.WALLETS][str(uid)]["balance"]


def test_free_fire_join_works_charges_and_locks_uid(env):
    fs, sent = env
    mk(fs, "T00001")
    r = T.join(1, "T00001", "123456789", "Rafi")
    assert (r["room_no"], r["slot_no"]) == (1, 1) and bal(fs, 1) == 900
    assert fs.data[db.TOURNAMENT_PLAYERS]["T00001__1"]["ff_uid"] == "123456789"
    assert fs.data[db.FF_UID_LOCKS]["123456789"]["uid"] == 1 and fs.data[db.USERS]["1"]["ff_uid"] == "123456789"
    with pytest.raises(T.TournamentError) as e:                 # same UID, other account
        T.join(2, "T00001", "123456789", "Other")
    assert e.value.code == "ff_uid_used_by_another_account" and bal(fs, 2) == 1000      # fee refunded
    assert sent


def test_ludo_join_needs_a_typed_name_and_no_uid(env):
    fs, _ = env
    mk(fs, "T00002", game_id="ludo", player_count=4, max_rooms=1, entry_cents=77)
    with pytest.raises(T.TournamentError) as e:
        T.join(1, "T00002", None, "")
    assert e.value.code == "invalid_ff_name" and bal(fs, 1) == 1000           # nothing charged
    r = T.join(1, "T00002", None, "Rafi King")
    assert (r["room_no"], r["slot_no"]) == (1, 1) and bal(fs, 1) == 923
    pl = fs.data[db.TOURNAMENT_PLAYERS]["T00002__1"]
    assert pl["ff_uid"] is None and pl["ff_name"] == "Rafi King"
    assert fs.data[db.GAME_ROOMS]["T00002-R1"]["game_id"] == "ludo"
    assert db.FF_UID_LOCKS not in fs.data                                     # no UID locks for Ludo
    assert fs.data[db.GAME_ROOMS]["T00002-R1"]["reveal_at"] == START - timedelta(minutes=5)


def test_ludo_same_name_cannot_be_used_twice_in_a_match_but_in_another_match(env):
    fs, _ = env
    mk(fs, "T00002", game_id="ludo", player_count=4, max_rooms=1, entry_cents=77)
    mk(fs, "T00003", game_id="ludo", player_count=4, max_rooms=1, entry_cents=77)
    T.join(1, "T00002", None, "Rafi King")
    with pytest.raises(T.TournamentError) as e:
        T.join(2, "T00002", None, "rafi  KING")
    assert e.value.code == "ludo_name_taken_in_this_match" and bal(fs, 2) == 1000
    T.join(2, "T00003", None, "Rafi King")                                    # another match is fine


def test_ludo_match_closes_after_four(env):
    fs, _ = env
    mk(fs, "T00002", game_id="ludo", player_count=4, max_rooms=1, entry_cents=77)
    for uid in (1, 2, 3, 4):
        assert T.join(uid, "T00002", None, f"Name{uid}")["slot_no"] == uid
    with pytest.raises(T.TournamentError) as e:
        T.join(5, "T00002", None, "Name5")
    assert e.value.code == "tournament_full" and bal(fs, 5) == 1000
    assert fs.data[db.TOURNAMENTS]["T00002"]["joined_count"] == 4
