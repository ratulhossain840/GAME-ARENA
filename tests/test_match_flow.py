# tests/test_match_flow.py
"""Room ID any time before the start, start/finish, time change, delete without touching money, free-match rule, 30-minute reminder."""
from datetime import datetime, timedelta, timezone

import pytest

from app import db
from app.services import tournaments as T
import fakefs

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def env(monkeypatch):
    fs = fakefs.install(monkeypatch, T)
    sent, events = [], []
    monkeypatch.setattr(T.notifications, "notify", lambda *a, **k: sent.append(a))
    class _Meta(type):
        def __instancecheck__(cls, o):                                  # real datetimes still count as datetimes
            return isinstance(o, datetime)
    monkeypatch.setattr(T, "datetime", _Meta("D", (datetime,), {"now": classmethod(lambda cls, tz=None: NOW)}))
    monkeypatch.setattr(T, "_announce_new", lambda *a, **k: None)
    monkeypatch.setattr(T, "seal", lambda v: "enc:" + v)
    monkeypatch.setattr(T.staff_events, "record", lambda *a, **k: events.append((a, k)))
    monkeypatch.setattr(T, "unseal", lambda v: v[4:])
    for uid in (1, 2, 3):
        fs.data.setdefault(db.USERS, {})[str(uid)] = {"uid": uid, "first_name": f"U{uid}", "player_id": f"GA10000{uid}"}
        fs.data.setdefault(db.WALLETS, {})[str(uid)] = {"balance": 1000}
    return fs, sent, events


def make(game="ludo", minutes=60, entry=77):
    data = {"game_id": game, "title_bn": "ম্যাচ", "title_en": "Match", "starts_at": NOW + timedelta(minutes=minutes), "player_count": 4 if game == "ludo" else 2,
            "max_rooms": 1 if game == "ludo" else 2, "kill_cents": 0, "entry_cents": entry, "prize_cents": 231, "booyah_cents": 231}
    return T.create_tournament("s1", data)


def test_room_one_exists_right_after_creating_so_staff_can_type_the_room_id(env):
    fs, _, _ = env
    tid = make()
    assert f"{tid}-R1" in fs.data[db.GAME_ROOMS]
    T.set_room_credentials(f"{tid}-R1", "55512")                     # before anyone joined
    assert fs.data[db.GAME_ROOMS][f"{tid}-R1"]["room_id_enc"] == "enc:55512"


def test_joining_keeps_the_room_id_staff_already_typed(env):
    fs, _, _ = env
    tid = make()
    T.set_room_credentials(f"{tid}-R1", "55512")
    T.join(1, tid, None, "Rafi")
    room = fs.data[db.GAME_ROOMS][f"{tid}-R1"]
    assert room["room_id_enc"] == "enc:55512" and room["filled"] == 1


def test_cannot_start_without_room_id_then_start_and_finish(env):
    fs, sent, _ = env
    tid = make()
    T.join(1, tid, None, "Rafi")
    with pytest.raises(T.TournamentError) as e:
        T.set_status(tid, "live")
    assert e.value.code == "room_credentials_missing"
    T.set_room_credentials(f"{tid}-R1", "55512")
    T.set_status(tid, "live")
    assert fs.data[db.TOURNAMENTS][tid]["status"] == "live"
    assert any("শুরু হয়েছে" in str(a) for a in sent)
    T.set_room_credentials(f"{tid}-R1", "99999")                      # a correction while live is allowed
    T.set_status(tid, "completed")
    assert fs.data[db.TOURNAMENTS][tid]["status"] == "completed"
    with pytest.raises(T.TournamentError) as e:
        T.set_room_credentials(f"{tid}-R1", "11111")
    assert e.value.code == "tournament_not_editable"


def test_free_match_needs_a_paid_join_before(env):
    fs, _, _ = env
    free = make("freefire", entry=0)
    paid = make("ludo")
    with pytest.raises(T.TournamentError) as e:
        T.join(1, free, "123456789", "Rafi")
    assert e.value.code == "free_needs_paid_entry"
    T.join(1, paid, None, "Rafi")                                     # one paid join...
    assert T.has_paid_entry(1) and not T.has_paid_entry(2)
    T.join(1, free, "123456789", "Rafi")                              # ...opens the free match


def test_changing_the_time_moves_the_reminders(env):
    fs, _, _ = env
    tid = make(minutes=60)
    fs.data[db.TOURNAMENTS][tid]["reminder_sent"] = True
    fs.data[db.TOURNAMENTS][tid]["staff_reminded"] = True
    T.update_tournament(tid, {"starts_at": NOW + timedelta(minutes=120)})
    d = fs.data[db.TOURNAMENTS][tid]
    assert d["starts_at"] == NOW + timedelta(minutes=120) and not d["reminder_sent"] and not d["staff_reminded"]
    with pytest.raises(T.TournamentError) as e:
        T.update_tournament(tid, {"starts_at": NOW + timedelta(minutes=2)})
    assert e.value.code == "start_time_too_soon"


def test_delete_removes_only_the_match_and_never_touches_money(env):
    fs, _, _ = env
    tid = make()
    T.join(1, tid, None, "Rafi")
    T.set_room_credentials(f"{tid}-R1", "55512")
    T.set_status(tid, "live")
    T.set_status(tid, "completed")
    before = dict(fs.data[db.WALLETS]["1"])
    r = T.delete_tournaments([tid, "T99999"])
    assert r["deleted"] == [tid] and r["missing"] == ["T99999"]
    assert tid not in fs.data[db.TOURNAMENTS] and f"{tid}-R1" not in fs.data.get(db.GAME_ROOMS, {})
    assert not [x for x in fs.data.get(db.TOURNAMENT_PLAYERS, {}).values() if x.get("tournament_id") == tid]
    assert fs.data[db.WALLETS]["1"] == before


def test_delete_of_a_paid_open_match_is_blocked_unless_forced(env):
    fs, _, _ = env
    tid = make()
    T.join(1, tid, None, "Rafi")
    r = T.delete_tournaments([tid])
    assert r["deleted"] == [] and r["blocked"][0]["id"] == tid and tid in fs.data[db.TOURNAMENTS]
    assert T.delete_tournaments([tid], force=True)["deleted"] == [tid]


def test_room_is_hidden_until_the_team_starts_the_match(env):
    fs, _, _ = env
    tid = make()
    T.join(1, tid, None, "Rafi")
    T.set_room_credentials(f"{tid}-R1", "55512")
    assert T.room_for_user(1, tid)["revealed"] is False
    T.set_status(tid, "live")
    assert T.room_for_user(1, tid)["revealed"] is True


def test_thirty_minute_staff_reminder_is_sent_once(env):
    fs, sent, events = env
    tid = make(minutes=25)
    T.reminder_sweep(); T.reminder_sweep()
    soon = [e for e in events if e[0][0] == "match_soon"]
    assert len(soon) == 1 and soon[0][1]["page"] == f"ludo/{tid}"
    far = make(minutes=90)
    T.reminder_sweep()
    assert len([e for e in events if e[0][0] == "match_soon"]) == 1 and far
