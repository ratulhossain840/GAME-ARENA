# tests/test_ludo.py
"""Ludo King tournaments: pure rules only (Firestore, routes and the Mini App are not exercised here)."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.core import money
from app.services import appconfig, channel as C, proofs, tournaments as T

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)


def ludo(**kw):
    base = {"game_id": "ludo", "status": "upcoming", "starts_at": NOW + timedelta(hours=1), "player_count": 4,
            "joined_count": 0, "max_rooms": 1, "entry_cents": 77, "prize_cents": 231, "booyah_cents": 231,
            "kill_cents": 0, "title_bn": "লুডু কিং ম্যাচ ১", "title_en": "Ludo King Match 1"}
    return {**base, **kw}


def ff(**kw):
    return ludo(game_id="freefire", player_count=10, max_rooms=3, **kw)


def join(t, **kw):
    args = dict(uid=1, ff_uid=None, already_joined=False, lock_owner=None, bound_ff_uid=None)
    return T.plan_join(t, NOW, **{**args, **kw})


def test_old_documents_without_game_id_are_free_fire():
    d = ff()
    d.pop("game_id")
    assert T.game_of(d) == "freefire" and T.game_of({"game_id": "weird"}) == "freefire"
    assert T.public_tournament("T1", d, NOW)["game_id"] == "freefire"


def test_public_view_tells_the_two_games_apart():
    a, b = T.public_tournament("T1", ludo(), NOW), T.public_tournament("T2", ff(), NOW)
    assert (a["game_id"], a["reveal_minutes"], a["needs_uid"], a["has_password"]) == ("ludo", 5, False, False)
    assert (b["game_id"], b["reveal_minutes"], b["needs_uid"], b["has_password"]) == ("freefire", 15, True, True)


def test_ludo_room_opens_five_minutes_before_free_fire_fifteen():
    start = NOW + timedelta(hours=1)
    assert T.reveal_time(start, "ludo") == start - timedelta(minutes=5)
    assert T.reveal_time(start, "freefire") == start - timedelta(minutes=15)
    assert T.reveal_time(start) == start - timedelta(minutes=15)
    assert T.reminder_minutes("ludo") == 5 and T.reminder_minutes("freefire") == 15


def test_ludo_join_needs_no_uid_and_ignores_uid_locks():
    assert join(ludo())["capacity"] == 4
    join(ludo(), lock_owner=999, bound_ff_uid="111111")          # Free Fire rules do not apply to Ludo


def test_free_fire_uid_rules_still_apply():
    with pytest.raises(T.TournamentError) as e:
        join(ff(), ff_uid="123456789", lock_owner=999)
    assert e.value.code == "ff_uid_used_by_another_account"
    with pytest.raises(T.TournamentError) as e:
        join(ff(), ff_uid="123456789", bound_ff_uid="987654321")
    assert e.value.code == "ff_uid_differs_from_your_registered_uid"


def test_a_ludo_match_holds_exactly_four_players():
    join(ludo(joined_count=3))
    with pytest.raises(T.TournamentError) as e:
        join(ludo(joined_count=4))
    assert e.value.code == "tournament_full"
    with pytest.raises(T.TournamentError) as e:
        join(ludo(), already_joined=True)
    assert e.value.code == "already_joined"


def test_ludo_name_comes_from_telegram():
    assert T.ludo_name({"first_name": "রাতুল <b>", "username": "x"}, 5) == "রাতুল b"
    assert T.ludo_name({"username": "ratul"}, 5) == "ratul"
    assert T.ludo_name({}, 5) == "Player 5"
    assert len(T.ludo_name({"first_name": "a" * 80}, 5)) == 30


def test_ludo_money_shows_as_whole_taka():
    assert C.ludo_bdt(77) == "৳১০০" and C.ludo_bdt(231) == "৳৩০০"
    assert C.ludo_bdt_en(77) == "৳100" and C.ludo_bdt_en(231) == "৳300"
    assert money.parse_usd("0.77") == 77 and money.parse_usd("2.31") == 231
    assert abs(money.cents_to_bdt(77) - Decimal("100")) < Decimal("0.2") and abs(money.cents_to_bdt(231) - Decimal("300")) < Decimal("0.4")


# ───────────── proofs ─────────────
def _ctx(tournament, **kw):
    m = {"match_code": "M-T00001-1"}
    base = dict(result_type="booyah", kills=0, match=m, tournament={**tournament, "status": "live"},
                player={"match_code": "M-T00001-1", "status": "registered"}, existing=None, now=NOW)
    return {**base, **kw}


def test_ludo_winner_proof_is_accepted_and_nothing_else():
    proofs.plan_submit(**_ctx(ludo()))
    for kw in ({"result_type": "top5"}, {"result_type": "participated"}, {"kills": 3}):
        with pytest.raises(proofs.ProofError) as e:
            proofs.plan_submit(**_ctx(ludo(), **kw))
        assert e.value.code == "invalid_result_type"


def test_free_fire_proof_rules_unchanged():
    proofs.plan_submit(**_ctx(ff(), result_type="top5", kills=7))


def test_ludo_pays_the_winner_prize_only():
    assert proofs.compute_reward(ludo(), 0, True) == 231
    assert proofs.compute_reward(ludo(), 0, False) == 0


# ───────────── texts ─────────────
def test_ludo_texts_say_300_taka_no_password_five_minutes_and_hide_free_fire_wording():
    t = ludo(starts_at=datetime(2026, 12, 20, 14, 30, tzinfo=timezone.utc))
    det = C.tournament_details(t)
    joined = "\n".join(det["bn"])
    assert "৳১০০" in joined and "৳৩০০" in joined and "৪ জন" in joined
    assert "কিল" not in joined and "বুইয়া" not in joined
    post = C.new_tournament_post(t)
    assert "৫ মিনিট" in post and "পাসওয়ার্ড লাগে না" in post and "লুডু" in post and "১৫ মিনিট" not in post
    w = C.ludo_winner_post(t, "Rafi <b>", 77, 231)
    assert "৳৩০০" in w and "কিল" not in w and "&lt;b&gt;" in w


def test_batch_notice_is_one_summary_not_fifty_posts():
    t = ludo(starts_at=datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc))
    last = t["starts_at"] + timedelta(minutes=15 * 49)
    bn, en = C.ludo_batch_text(t, 50, last)
    post = C.ludo_batch_post(t, 50, last)
    assert "৫০টি" in bn and "৫০টি" in post and "50 matches" in en
    assert "৳১০০" in post and "৳৩০০" in post
    for text in (bn, en, post):                                   # nothing private goes out
        assert "bKash" not in text and "TrxID" not in text


def test_bulk_rules():
    with pytest.raises(T.TournamentError) as e:
        T.create_many("s", {"game_id": "freefire"}, 5, 15)
    assert e.value.code == "bulk_is_for_ludo_only"
    for count, interval, code in ((0, 15, "invalid_count"), (61, 15, "invalid_count"), (True, 15, "invalid_count"),
                                  (5, 0, "invalid_interval"), (5, 241, "invalid_interval")):
        with pytest.raises(T.TournamentError) as e:
            T.create_many("s", {"game_id": "ludo", "starts_at": NOW}, count, interval)
        assert e.value.code == code
    assert T._bn_num(12) == "১২"


def test_ludo_default_rules_exist_and_differ_from_free_fire():
    assert "ludo_rules_bn" in appconfig.TEXT_DEFAULTS and "ludo_rules_en" in appconfig.TEXT_DEFAULTS
    assert "AWM" not in appconfig.TEXT_DEFAULTS["ludo_rules_bn"]
    assert "৫ মিনিট" in appconfig.TEXT_DEFAULTS["ludo_rules_bn"]


# ───────────── creating matches (fake database) ─────────────
class _Doc:
    def __init__(self, store, key): self.store, self.key = store, key
    def set(self, data): self.store[self.key] = data


class _Col:
    def __init__(self, store): self.store = store
    def document(self, key): return _Doc(self.store, key)


class _FS:
    def __init__(self): self.store = {}
    def collection(self, name): return _Col(self.store)


@pytest.fixture
def fake_db(monkeypatch):
    import sys
    import types
    fa = types.ModuleType("firebase_admin")
    fa.firestore = types.SimpleNamespace(SERVER_TIMESTAMP="TS")
    monkeypatch.setitem(sys.modules, "firebase_admin", fa)
    fs, n = _FS(), {"i": 0}
    monkeypatch.setattr(T.db, "get_db", lambda: fs)

    def seq(name):
        n["i"] += 1
        return n["i"]
    monkeypatch.setattr(T.db, "next_sequence", seq)
    sent = []
    monkeypatch.setattr(T, "_announce_new", lambda tid, data: sent.append(("one", tid)))
    monkeypatch.setattr(T, "_announce_batch", lambda ids, data, count, interval_minutes: sent.append(("batch", list(ids), count)))
    monkeypatch.setattr(T, "datetime", type("D", (datetime,), {"now": classmethod(lambda cls, tz=None: NOW)}))
    return fs, sent


def _data(**kw):
    return {"game_id": "ludo", "title_bn": "লুডু কিং ম্যাচ", "title_en": "Ludo King Match", "starts_at": NOW + timedelta(hours=1),
            "player_count": 99, "max_rooms": 25, "kill_cents": 50, "entry_cents": 77, "prize_cents": 231, **kw}


def test_ludo_match_is_forced_to_four_players_one_room_winner_only(fake_db):
    fs, _ = fake_db
    tid = T.create_tournament("staff1", _data())
    d = fs.store[tid]
    assert (d["game_id"], d["player_count"], d["max_rooms"], d["kill_cents"], d["booyah_cents"]) == ("ludo", 4, 1, 0, 231)


def test_bulk_creates_fifty_matches_with_one_summary(fake_db):
    fs, sent = fake_db
    r = T.create_many("staff1", _data(), 50, 15)
    assert len(r["created"]) == 50 and r["stopped_because"] is None
    docs = [fs.store[i] for i in r["created"]]
    assert docs[1]["starts_at"] - docs[0]["starts_at"] == timedelta(minutes=15)
    assert docs[49]["starts_at"] - docs[0]["starts_at"] == timedelta(minutes=15 * 49)
    assert docs[0]["title_bn"].endswith(" ১") and docs[49]["title_bn"].endswith(" ৫০") and docs[49]["title_en"].endswith(" 50")
    assert all(d["game_id"] == "ludo" and d["max_rooms"] == 1 and d["player_count"] == 4 for d in docs)
    assert sent == [("batch", r["created"], 50)]                 # ONE summary, no per-match notice


def test_bulk_with_a_start_time_that_is_too_soon_creates_nothing(fake_db):
    fs, sent = fake_db
    with pytest.raises(T.TournamentError) as e:
        T.create_many("staff1", _data(starts_at=NOW + timedelta(minutes=2)), 5, 15)
    assert e.value.code == "start_time_too_soon" and not fs.store and not sent
