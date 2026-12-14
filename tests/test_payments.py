# tests/test_payments.py
"""Validation and money rules of deposits/withdrawals. The Firestore transactions themselves cannot run
here (no database): test one real deposit and one real withdrawal with a tiny amount after deploying."""
import importlib

import pytest

from app.services import payments as p
from app.services import staff


def err(fn, *a):
    with pytest.raises(p.PaymentError) as e:
        fn(*a)
    return e.value.code


# ───────────── accounts ─────────────
@pytest.mark.parametrize("raw,out", [("01712345678", "01712345678"), ("+8801712345678", "01712345678"),
                                     ("8801712345678", "01712345678"), ("০১৭১২৩৪৫৬৭৮", "01712345678"),
                                     (" 017-1234 5678 ", "01712345678")])
def test_mobile_accounts(raw, out):
    assert p.normalize_account("bkash", raw) == out
    assert p.normalize_account("nagad", raw) == out


@pytest.mark.parametrize("bad", ["", "0171234567", "02712345678", "abc", "017123456789", "01212345678"])
def test_bad_mobile_accounts(bad):
    assert err(p.normalize_account, "bkash", bad) == "invalid_account"


def test_evm_address():
    a = "0x" + "AbCdEf0123" * 4
    assert p.normalize_account("usdt_bep20", a) == a.lower()
    for bad in ("0x123", "1x" + "a" * 40, "0x" + "g" * 40, "", "0x" + "a" * 41):
        assert err(p.normalize_account, "usdt_bep20", bad) == "invalid_account"


def test_unknown_method():
    assert err(p.normalize_account, "paypal", "x") == "unsupported_method"
    assert err(p.amount_to_cents, "erc20", "5") == "unsupported_method"


# ───────────── transaction ids ─────────────
def test_txn_ids():
    assert p.normalize_txn("bkash", " 9f3k2lm0qa ") == "9F3K2LM0QA"
    assert err(p.normalize_txn, "bkash", "abc") == "invalid_txn_id"
    assert err(p.normalize_txn, "nagad", "ab cd!ef12") == "invalid_txn_id"
    h = "0x" + "AB" * 32
    assert p.normalize_txn("usdt_bep20", h) == h.lower()
    assert err(p.normalize_txn, "usdt_bep20", "0x" + "ab" * 31) == "invalid_txn_id"
    assert err(p.normalize_txn, "usdt_bep20", "9F3K2LM0QA") == "invalid_txn_id"


def test_same_txn_in_different_case_is_the_same_lock():
    assert p.normalize_txn("bkash", "abc12345") == p.normalize_txn("bkash", "ABC12345")


# ───────────── amounts ─────────────
def test_taka_deposit_is_converted_down_at_130():
    assert p.amount_to_cents("bkash", "130") == 100
    assert p.amount_to_cents("nagad", "1300") == 1000
    assert p.amount_to_cents("bkash", "১৩০") == 100
    assert p.amount_to_cents("bkash", "259") == 199          # never rounds up


def test_usdt_is_one_to_one():
    assert p.amount_to_cents("usdt_bep20", "12.5") == 1250


@pytest.mark.parametrize("bad", ["", "0", "-5", "abc", "1e3", "0.00", "1.234"])
def test_bad_amounts(bad):
    with pytest.raises(p.PaymentError):
        p.amount_to_cents("bkash" if bad != "1.234" else "usdt_bep20", bad)


def test_one_taka_is_below_one_cent_and_refused():
    assert err(p.amount_to_cents, "bkash", "1") == "invalid_amount"


def test_limits():
    p.check_limits(100, 100, 1000)
    assert err(p.check_limits, 99, 100, 1000) == "amount_below_minimum"
    assert err(p.check_limits, 1001, 100, 1000) == "amount_above_maximum"
    p.check_limits(10**8, 100, 0)                            # 0 = no maximum


# ───────────── configuration ─────────────
def test_config_defaults_are_closed():
    cfg = p._clean_cfg(None)
    assert set(cfg) == set(p.METHODS)
    assert all(not c["deposit_enabled"] and not c["withdraw_enabled"] for c in cfg.values())


def test_config_rejects_junk_values():
    cfg = p._clean_cfg({"bkash": {"min_deposit_cents": -5, "max_deposit_cents": "9", "deposit_enabled": 1,
                                  "deposit_account": "01712345678" * 30}})
    c = cfg["bkash"]
    assert c["min_deposit_cents"] == 100 and c["max_deposit_cents"] == 100_000
    assert c["deposit_enabled"] is True and len(c["deposit_account"]) == 120


def test_player_config_hides_switched_off_methods(monkeypatch):
    monkeypatch.setattr(p, "get_config", lambda: p._clean_cfg(
        {"bkash": {"deposit_enabled": True, "deposit_account": "01711111111"}}))
    out = p.public_config()
    assert [m["method"] for m in out["methods"]] == ["bkash"]
    assert out["bdt_per_usd"] == 130 and out["usdt_per_usd"] == 1
    assert out["methods"][0]["deposit_account"] == "01711111111"


def test_deposit_with_no_account_is_not_offered(monkeypatch):
    monkeypatch.setattr(p, "get_config", lambda: p._clean_cfg({"nagad": {"deposit_enabled": True, "deposit_account": ""}}))
    assert p.public_config()["methods"][0]["deposit_enabled"] is False


# ───────────── views and permissions ─────────────
def test_player_views_hide_internal_fields():
    d = {"id": "D000001", "method": "bkash", "amount_input": "130", "cents": 100, "txn_id": "ABC123", "status": "pending",
         "uid": 5, "reviewed_by": "staff1", "screenshot_url": "https://i.ibb.co/x.jpg", "sender": "01711111111"}
    assert set(p.public_deposit(d)) == {"id", "method", "amount_input", "cents", "credited_cents", "status", "txn_id",
                                        "reject_reason", "created_at"}
    w = {"id": "W000001", "method": "usdt_bep20", "account": "0x" + "ab" * 20, "cents": 500, "status": "pending", "uid": 5,
         "reviewed_by": "s"}
    v = p.public_withdrawal(w)
    assert "reviewed_by" not in v and "uid" not in v and "…" in v["account"]


def test_only_management_can_review_payments():
    for role in ("operations", "support", "team"):
        assert not staff.has_permission(role, "payments.review")
        assert not staff.has_permission(role, "settings.manage")
    assert staff.has_permission("management", "payments.review")


@pytest.mark.parametrize("name", ["payments", "staff_payments"])
def test_router_modules_import(name):
    importlib.import_module(f"app.routers.{name}")
