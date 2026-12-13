# tests/test_gameskinbo.py
"""GamesKinbo service logic. The provider and Firestore are replaced by in-memory fakes:
no real API call is made here, so these tests do NOT prove the live integration works."""
import logging
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.core.security import RateLimiter
from app.services import gameskinbo as gk

KEY = "SECRET-KEY-1234567890"
SAMPLE = {"AccountInfo": {"AccountName": "RTX|Ratul", "AccountLevel": 63, "AccountEXP": 1234567,
                          "AccountRegion": "BD", "AccountLikes": 900, "AccountLastLogin": "1700000000",
                          "AccountCreateTime": "1600000000", "AccountSeasonId": 40},
          "AccountProfileInfo": {"BrMaxRank": 320, "BrRankPoint": 4100, "CsMaxRank": 318, "CsRankPoint": 70}}


# ───────────── pure helpers ─────────────
def test_parse_documented_sample():
    f, extra = gk.parse_response(SAMPLE)
    assert f["nickname"] == "RTX|Ratul" and f["level"] == 63 and f["br_max_rank"] == 320
    assert extra == {}


def test_missing_fields_stay_none_and_listed_as_not_available():
    f, _ = gk.parse_response({"AccountInfo": {"AccountName": "A"}})
    p = gk.public_player("123456", f, {})
    assert p["level"] is None and "level" in p["not_available"] and "nickname" not in p["not_available"]


def test_unknown_fields_are_kept_not_invented():
    body = {**SAMPLE, "GuildInfo": {"GuildName": "X"}}
    body["AccountInfo"] = {**SAMPLE["AccountInfo"], "NewField": 5}
    _, extra = gk.parse_response(body)
    assert extra["GuildInfo"] == {"GuildName": "X"} and extra["AccountInfo"] == {"NewField": 5}


@pytest.mark.parametrize("bad", [None, [], "x", {}, {"AccountInfo": "no"}])
def test_bad_provider_body_rejected(bad):
    with pytest.raises(gk.GameskinboError) as e:
        gk.parse_response(bad)
    assert e.value.code == "invalid_provider_response"


def test_control_characters_stripped():
    f, _ = gk.parse_response({"AccountInfo": {"AccountName": "a\x00b\x1fc"}})
    assert f["nickname"] == "abc"


def test_uid_normalization_and_bengali_digits():
    assert gk.normalize_uid(" ১২৩৪৫৬৭৮৯ ") == "123456789"
    for bad in ("", "12345", "12a456789", "1" * 15, None, "123 456 789"):
        with pytest.raises(gk.GameskinboError):
            gk.normalize_uid(bad)


def test_region_validation(monkeypatch):
    monkeypatch.setattr(gk, "settings", SimpleNamespace(gameskinbo_regions=""))
    assert gk.normalize_region("bd") == "BD" and gk.normalize_region(None) is None and gk.normalize_region("") is None
    with pytest.raises(gk.GameskinboError) as e:
        gk.normalize_region("XX")
    assert e.value.code == "unsupported_region"
    monkeypatch.setattr(gk, "settings", SimpleNamespace(gameskinbo_regions="bd, pk"))
    assert gk.regions() == ("BD", "PK")


def test_name_match_is_only_a_hint():
    assert gk.name_match("RTX Ratul", "rtxratul") == "match"
    assert gk.name_match("abc", "xyz") == "mismatch"
    assert gk.name_match(None, "x") == "unknown" and gk.name_match("x", None) == "unknown"


@pytest.mark.parametrize("v,out", [("=HYPERLINK(1)", "'=HYPERLINK(1)"), ("+1", "'+1"), ("-1", "'-1"),
                                   ("@a", "'@a"), ("ok", "ok"), (None, ""), (5, "5")])
def test_csv_safe(v, out):
    assert gk.csv_safe(v) == out


def test_error_detail_has_bangla_and_english_and_no_key():
    d = gk.GameskinboError("quota_exhausted", 503).detail()
    assert d["message_bn"] and d["message_en"] and "KEY" not in str(d)
    assert gk.GameskinboError("nonsense").detail()["message_en"] == "nonsense"


# ───────────── lookup flow with fakes ─────────────
class Env:
    def __init__(self):
        self.cache: dict = {}
        self.calls: list = []
        self.responses: list = []        # items: (status, body) or an Exception instance
        self.counters: list = []
        self.logs: list = []


@pytest.fixture
def env(monkeypatch):
    e = Env()
    monkeypatch.setattr(gk, "settings", SimpleNamespace(gameskinbo_api_key=KEY, gameskinbo_rpm=5, gameskinbo_regions=""))
    monkeypatch.setattr(gk, "limiter", RateLimiter())
    monkeypatch.setattr(gk, "_exhausted_until", 0.0)
    monkeypatch.setattr(gk, "get_settings", lambda: {"cache_hours": 24})
    monkeypatch.setattr(gk, "_read_cache", lambda uid: e.cache.get(uid))
    monkeypatch.setattr(gk, "_write_cache", lambda uid, f, x, r: e.cache.__setitem__(
        uid, {"uid": uid, "player": f, "extra_json": gk._extra_json(x), "fetched_at": datetime.now(timezone.utc)}))
    monkeypatch.setattr(gk, "_record", lambda kind: e.counters.append(kind))
    monkeypatch.setattr(gk, "_log_search", lambda staff, uid, region, source, error: e.logs.append((source, error)))

    def fake_http(path, params):
        e.calls.append((path, params))
        r = e.responses.pop(0) if e.responses else (200, SAMPLE)
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(gk, "_http_get", fake_http)
    return e


STAFF = {"id": "s1", "display_name": "Ops"}


def test_first_lookup_calls_provider_then_cache_serves_second(env):
    a = gk.lookup("123456789", "BD", STAFF)
    b = gk.lookup("১২৩৪৫৬৭৮৯", None, STAFF)
    assert a["source"] == "api" and b["source"] == "cache" and len(env.calls) == 1
    assert env.calls[0][1] == {"uid": "123456789", "region": "BD"}
    assert "cache_hits" in env.counters and "api_calls" in env.counters


def test_refresh_forces_provider_call(env):
    gk.lookup("123456789", None, STAFF)
    assert gk.lookup("123456789", None, STAFF, refresh=True)["source"] == "api"
    assert len(env.calls) == 2


def test_expired_cache_is_refetched(env):
    gk.lookup("123456789", None, STAFF)
    env.cache["123456789"]["fetched_at"] -= timedelta(hours=25)
    assert gk.lookup("123456789", None, STAFF)["source"] == "api" and len(env.calls) == 2


def test_no_key_configured(env, monkeypatch):
    monkeypatch.setattr(gk.settings, "gameskinbo_api_key", "")
    with pytest.raises(gk.GameskinboError) as e:
        gk.lookup("123456789")
    assert e.value.code == "api_not_configured" and env.calls == []


def test_invalid_input_never_reaches_provider(env):
    with pytest.raises(gk.GameskinboError):
        gk.lookup("abc")
    with pytest.raises(gk.GameskinboError):
        gk.lookup("123456789", "ZZ")
    assert env.calls == []


def test_401_maps_to_unauthorized_and_is_not_cached(env):
    env.responses = [(401, {"error": "x"})]
    with pytest.raises(gk.GameskinboError) as e:
        gk.lookup("123456789")
    assert e.value.code == "provider_unauthorized" and env.cache == {}


@pytest.mark.parametrize("status", [402, 404])
def test_invalid_uid_from_provider(env, status):
    env.responses = [(status, {"error": "Invalid UID or server error"})]
    with pytest.raises(gk.GameskinboError) as e:
        gk.lookup("123456789")
    assert e.value.code == "provider_invalid_uid"


def test_provider_rate_limit_is_not_quota(env):
    env.responses = [(429, {"error": "Rate limit exceeded. Slow down."})]
    with pytest.raises(gk.GameskinboError) as e:
        gk.lookup("123456789")
    assert e.value.code == "provider_rate_limited" and e.value.retry_after == 60


def test_quota_exhausted_pauses_calls_and_never_pretends_success(env):
    env.responses = [(429, {"error": "API limit exceeded", "used": 50, "limit": 50})]
    with pytest.raises(gk.GameskinboError) as e:
        gk.lookup("123456789")
    assert e.value.code == "quota_exhausted"
    with pytest.raises(gk.GameskinboError) as e2:                      # paused: no second provider call
        gk.lookup("222222222")
    assert e2.value.code == "quota_exhausted" and len(env.calls) == 1


def test_quota_exhausted_falls_back_to_stale_cache_with_warning(env):
    gk.lookup("123456789")
    env.cache["123456789"]["fetched_at"] -= timedelta(hours=30)
    env.responses = [(429, {"used": 50, "limit": 50})]
    r = gk.lookup("123456789")
    assert r["stale"] is True and r["warning"] == "quota_exhausted" and r["source"] == "cache"


def test_timeout_retried_once_then_error(env):
    env.responses = [gk._Network("Timeout"), gk._Network("Timeout")]
    with pytest.raises(gk.GameskinboError) as e:
        gk.lookup("123456789")
    assert e.value.code == "provider_timeout" and len(env.calls) == 2


def test_timeout_then_success(env):
    env.responses = [gk._Network("Timeout"), (200, SAMPLE)]
    assert gk.lookup("123456789")["source"] == "api" and len(env.calls) == 2


def test_server_error_not_retried(env):
    env.responses = [(500, None)]
    with pytest.raises(gk.GameskinboError) as e:
        gk.lookup("123456789")
    assert e.value.code == "provider_error" and len(env.calls) == 1


def test_garbage_body_rejected_not_cached(env):
    env.responses = [(200, {"hello": "world"})]
    with pytest.raises(gk.GameskinboError) as e:
        gk.lookup("123456789")
    assert e.value.code == "invalid_provider_response" and env.cache == {}


def test_local_per_minute_limit(env):
    for i in range(5):
        gk.lookup(f"10000000{i}")
    with pytest.raises(gk.GameskinboError) as e:
        gk.lookup("199999999")
    assert e.value.code == "rate_limited_local" and e.value.retry_after and len(env.calls) == 5
    assert gk.lookup("100000000")["source"] == "cache"                 # cached UIDs still work


def test_key_never_leaks_into_errors_logs_or_results(env, caplog):
    caplog.set_level(logging.DEBUG)
    env.responses = [(401, {"error": KEY}), gk._Network("Timeout"), gk._Network("Timeout"), (200, SAMPLE)]
    texts = []
    for uid in ("111111111", "222222222"):
        try:
            texts.append(str(gk.lookup(uid)))
        except gk.GameskinboError as e:
            texts.append(str(e.detail()))
    texts.append(str(gk.lookup("222222222")))
    assert KEY not in " ".join(texts) and KEY not in caplog.text
    assert KEY not in str(gk.public_player("1", gk.parse_response(SAMPLE)[0], {}))


def test_search_log_written_only_when_staff_given(env):
    gk.lookup("123456789", None, STAFF)
    assert env.logs[-1] == ("api", None)


def test_api_status_masks_key(monkeypatch):
    monkeypatch.setattr(gk, "settings", SimpleNamespace(gameskinbo_api_key=KEY, gameskinbo_rpm=5, gameskinbo_regions=""))
    monkeypatch.setattr(gk, "usage_summary", lambda *a, **k: {})
    monkeypatch.setattr(gk, "fetch_quota", lambda: None)
    monkeypatch.setattr(gk, "get_settings", lambda: {"cache_hours": 24})
    s = gk.api_status()
    assert s["key_hint"] == "••••7890" and KEY not in str(s) and s["provider_quota"] is None
    assert s["provider_quota_note"]


def test_router_module_imports():
    import importlib
    m = importlib.import_module("app.routers.staff_players")
    assert m.router is not None
