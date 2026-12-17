# tests/test_core.py
import hashlib
import hmac
import json
import time
from decimal import Decimal
from urllib.parse import urlencode

import pytest

from app.core.telegram_auth import InitDataError, validate_init_data

TOKEN = "123456:TEST_TOKEN_NOT_REAL"


def make_init_data(token=TOKEN, user=None, auth_date=None, tamper=False):
    user = user or {"id": 777, "first_name": "রাতুল", "username": "ratul"}
    fields = {"auth_date": str(auth_date or int(time.time())),
              "user": json.dumps(user, ensure_ascii=False), "query_id": "AAH"}
    dcs = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
    if tamper:
        fields["user"] = json.dumps({**user, "id": 1}, ensure_ascii=False)
    return urlencode(fields)


def test_valid_init_data_keeps_bangla_name():
    u = validate_init_data(make_init_data(), TOKEN)
    assert u.id == 777 and u.first_name == "রাতুল"


def test_tampered_user_rejected():
    with pytest.raises(InitDataError, match="bad_signature"):
        validate_init_data(make_init_data(tamper=True), TOKEN)


def test_wrong_token_rejected():
    with pytest.raises(InitDataError, match="bad_signature"):
        validate_init_data(make_init_data(), "999:OTHER")


def test_expired_rejected():
    old = int(time.time()) - 7200
    with pytest.raises(InitDataError, match="expired"):
        validate_init_data(make_init_data(auth_date=old), TOKEN, max_age_seconds=3600)


def test_missing_and_garbage():
    for bad in ["", "hash=abc", "user=%7B%7D", "a" * 5000]:
        with pytest.raises(InitDataError):
            validate_init_data(bad, TOKEN)


# ───────────── keep-alive ─────────────
def test_keepalive_interval_is_clamped(monkeypatch):
    from app import keepalive
    for raw, want in (("300", 300), ("5", 60), ("99999", 600), ("abc", 300)):
        monkeypatch.setenv("KEEPALIVE_SECONDS", raw)
        assert keepalive.interval_seconds() == want
    monkeypatch.delenv("KEEPALIVE_SECONDS")
    assert keepalive.interval_seconds() == 300


def test_keepalive_targets_use_render_url_and_https_only(monkeypatch):
    from types import SimpleNamespace
    from app import keepalive
    monkeypatch.setattr(keepalive, "settings", SimpleNamespace(webapp_url="https://a.onrender.com"))
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://b.onrender.com/")
    assert keepalive.targets() == ["https://b.onrender.com/healthz", "https://a.onrender.com/healthz"]
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://a.onrender.com")
    assert keepalive.targets() == ["https://a.onrender.com/healthz"]
    monkeypatch.setattr(keepalive, "settings", SimpleNamespace(webapp_url="http://x"))
    monkeypatch.delenv("RENDER_EXTERNAL_URL")
    assert keepalive.targets() == [] and keepalive.enabled() is False
