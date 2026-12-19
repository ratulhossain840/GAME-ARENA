# tests/test_dashboard_features.py
"""Staff activity feed, dashboard, Admin bot delivery, match editing, player list/ban, Telegram staff login, rules."""
from datetime import datetime, timedelta, timezone

import pytest

from app import db
from app.core.telegram_auth import validate_init_data
from app.services import appconfig, staff as staffsvc, staff_events as E, tournaments as T
import fakefs

START = datetime.now(timezone.utc) + timedelta(hours=2)


@pytest.fixture
def env(monkeypatch):
    fs = fakefs.install(monkeypatch, T)
    sent = []
    monkeypatch.setattr(T.notifications, "notify", lambda *a, **k: sent.append(a))
    E.Cache.dash = E.Cache.recipients = None
    monkeypatch.delenv("ADMIN_TELEGRAM_IDS", raising=False)
    for uid in (1, 2, 3):
        fs.data.setdefault(db.USERS, {})[str(uid)] = {"uid": uid, "first_name": f"U{uid}", "player_id": f"GA10000{uid}", "status": "active",
                                                      "created_at": datetime(2026, 12, 1 + uid, tzinfo=timezone.utc)}
        fs.data.setdefault(db.WALLETS, {})[str(uid)] = {"balance": 1000}
    return fs, sent


def mk(fs, tid, **kw):
    base = {"game_id": "freefire", "title_bn": "ম্যাচ", "title_en": "Match", "status": "upcoming", "starts_at": START,
            "player_count": 2, "joined_count": 0, "max_rooms": 2, "entry_cents": 100, "prize_cents": 0,
            "kill_cents": 0, "booyah_cents": 0}
    fs.data.setdefault(db.TOURNAMENTS, {})[tid] = {**base, **kw}


def test_join_records_event_and_counts_today(env):
    fs, _ = env
    mk(fs, "T00001")
    T.join(1, "T00001", "123456789", "Rafi")
    d = E.dashboard(force=True)
    assert d["today"]["joins"] == 1
    assert d["events"][0]["kind"] == "join" and "GA100001" in d["events"][0]["text"] and "123456789" in d["events"][0]["text"]
    assert d["counts"]["users"] == 3 and d["counts"]["upcoming_tournaments"] == 1


def test_ludo_join_event_shows_typed_name(env):
    fs, _ = env
    mk(fs, "T00002", game_id="ludo", player_count=4, max_rooms=1)
    T.join(2, "T00002", None, "LudoRafi")
    assert "LudoRafi" in E.recent(5)[0]["text"]


def test_record_never_raises(monkeypatch):
    monkeypatch.setattr(E.db, "get_db", lambda: (_ for _ in ()).throw(RuntimeError("down")))
    E.record("join", "x")                                         # must not raise
    E.record("nonsense", "x")


def test_events_never_leak_secrets(env):
    # the deposit text carries the method and amount only, never the TrxID or the account number
    src = open("app/services/payments.py", encoding="utf-8").read()
    for line in src.splitlines():
        if "staff_events.record(" in line or ("who_uid" in line and "f\"" in line):
            assert "txn" not in line.lower() and "account" not in line.lower(), line


def test_deliver_coalesces_and_filters_by_role(env, monkeypatch):
    fs, _ = env
    monkeypatch.setenv("ADMIN_TELEGRAM_IDS", "111")
    fs.data[db.STAFF_ACCOUNTS] = {"s1": {"role": "support", "is_active": True, "telegram_id": 222, "email": "a@b.co"}}
    for i in range(3):
        E.record("join", f"p{i} joined")
    E.record("deposit_request", "dep")
    E.record("ticket", "help")
    E.record("deposit_approved", "no push")
    out = []
    res = E.deliver_due(lambda tg, text, page: out.append((tg, text, page)))
    owner = [o for o in out if o[0] == 111]
    support = [o for o in out if o[0] == 222]
    assert len(owner) == 3 and any("(3)" in o[1] for o in owner)          # joins in ONE message, plus deposit + ticket
    assert [o[2] for o in support] == ["support"]                          # support role only gets tickets
    assert res["events"] == 6
    assert E.deliver_due(lambda *a: out.append(a))["messages"] == 0       # nothing is sent twice


def test_stale_events_not_pushed(env, monkeypatch):
    fs, _ = env
    monkeypatch.setenv("ADMIN_TELEGRAM_IDS", "111")
    E.record("deposit_request", "old")
    for d in fs.data[db.STAFF_EVENTS].values():
        d["created_at"] = datetime.now(timezone.utc) - timedelta(hours=3)
    out = []
    E.deliver_due(lambda *a: out.append(a))
    assert out == [] and all(d["delivered"] for d in fs.data[db.STAFF_EVENTS].values())


def test_no_recipients_means_no_reads(env):
    assert E.deliver_due(lambda *a: None) == {"events": 0, "messages": 0, "errors": 0}


def test_edit_match_before_start_only(env):
    fs, sent = env
    mk(fs, "T00003", entry_cents=100, prize_cents=500, kill_cents=10, booyah_cents=200)
    new_start = START + timedelta(hours=1)
    r = T.update_tournament("T00003", {"entry_cents": 150, "starts_at": new_start, "title_bn": "নতুন নাম", "player_count": 10})
    assert r["entry_cents"] == 150 and fs.data[db.TOURNAMENTS]["T00003"]["player_count"] == 10
    fs.data[db.TOURNAMENTS]["T00003"]["status"] = "live"
    with pytest.raises(T.TournamentError) as e:
        T.update_tournament("T00003", {"entry_cents": 1})
    assert e.value.code == "tournament_not_editable"


def test_edit_blocks_player_count_after_join_and_past_time(env):
    fs, _ = env
    mk(fs, "T00004", joined_count=1)
    with pytest.raises(T.TournamentError) as e:
        T.update_tournament("T00004", {"player_count": 5})
    assert e.value.code == "players_already_joined"
    with pytest.raises(T.TournamentError) as e:
        T.update_tournament("T00004", {"starts_at": datetime.now(timezone.utc) + timedelta(minutes=1)})
    assert e.value.code == "start_time_too_soon"


def test_edit_ludo_prize_sets_booyah(env):
    fs, _ = env
    mk(fs, "T00005", game_id="ludo", player_count=4, max_rooms=1, prize_cents=231, booyah_cents=231)
    T.update_tournament("T00005", {"prize_cents": 300, "kill_cents": 9, "player_count": 50})
    t = fs.data[db.TOURNAMENTS]["T00005"]
    assert t["prize_cents"] == t["booyah_cents"] == 300 and t["player_count"] == 4 and t.get("kill_cents", 0) == 0


def test_players_list_pages_and_banned_tab(env):
    from app.routers import staff_ops as ops
    fs, _ = env
    fs.data[db.USERS]["2"].update(status="banned", ban_reason="cheat", banned_by="Owner", banned_at=datetime.now(timezone.utc))
    page1 = ops._list_users("all", None, 2)
    assert [u["uid"] for u in page1["items"]] == [3, 2] and page1["next"] == "2"
    page2 = ops._list_users("all", page1["next"], 2)
    assert [u["uid"] for u in page2["items"]] == [1] and page2["next"] is None
    banned = ops._list_users("banned", None, 40)
    assert [u["uid"] for u in banned["items"]] == [2] and banned["items"][0]["ban_reason"] == "cheat"


def test_telegram_staff_login(env, monkeypatch):
    fs, _ = env
    monkeypatch.setattr(staffsvc, "create_staff_token", lambda *a: "tok")
    monkeypatch.setattr(staffsvc, "audit", lambda *a, **k: None)
    fs.data[db.STAFF_ACCOUNTS] = {"m1": {"email": "o@x.co", "display_name": "Owner", "role": "management", "is_active": True},
                                  "s1": {"email": "s@x.co", "display_name": "Sup", "role": "support", "is_active": True, "telegram_id": 222},
                                  "s2": {"email": "d@x.co", "display_name": "Off", "role": "support", "is_active": False, "telegram_id": 333}}
    assert staffsvc.login_telegram(222, [], "1.1.1.1")["staff"]["role"] == "support"
    assert staffsvc.login_telegram(111, [111], "1.1.1.1")["staff"]["role"] == "management"     # owner id from the environment
    for stranger in (999, 333):                                                                  # unknown / deactivated account
        with pytest.raises(staffsvc.StaffError) as e:
            staffsvc.login_telegram(stranger, [111], "1.1.1.1")
        assert e.value.code == "not_authorized"


def test_staff_telegram_id_unique(env):
    fs, _ = env
    fs.data[db.STAFF_ACCOUNTS] = {"a": {"role": "support", "is_active": True, "telegram_id": 222222, "email": "a@b.co"},
                                  "b": {"role": "support", "is_active": True, "email": "b@b.co"}}
    with pytest.raises(staffsvc.StaffError) as e:
        staffsvc.update_account("b", "x", None, None, telegram_id=222222)
    assert e.value.code == "telegram_id_in_use"
    assert staffsvc.update_account("b", "b", None, None, telegram_id=444444)["telegram_id"] == 444444       # may set own id


def test_new_rules_have_no_awm_or_grenade_lines():
    for text in (appconfig.TEXT_DEFAULTS["rules_bn"], appconfig.TEXT_DEFAULTS["rules_en"]):
        assert not any(m in text for m in appconfig.LEGACY_FF_MARKERS)
    assert "চিটিং" in appconfig.TEXT_DEFAULTS["rules_bn"] and "হ্যাক" in appconfig.TEXT_DEFAULTS["rules_bn"]
    assert "নামের সাথে মিলতে" in appconfig.TEXT_DEFAULTS["ludo_rules_bn"]


def test_saved_legacy_rules_are_replaced(env, monkeypatch):
    fs, _ = env
    appconfig._cache = None
    fs.data[db.SYSTEM_SETTINGS] = {"app": {"value": {"rules_bn": "১. AWM ব্যবহার করা যাবে না।", "ludo_rules_bn": "আমার লুডু নিয়ম"}}}
    g = appconfig.get()
    assert "AWM" not in g["rules_bn"] and g["ludo_rules_bn"] == "আমার লুডু নিয়ম"
    appconfig._cache = None
