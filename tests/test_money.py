# tests/test_money.py
"""Fixed rate 1 USD = 130 BDT, integer cents, never more credit than money received."""
from decimal import Decimal

import pytest

from app.core import money
from app.services import appconfig, wallet


def test_rate_is_fixed_at_130():
    assert money.BDT_PER_USD == 130
    assert money.cents_to_bdt(100) == Decimal("130.00")
    assert money.cents_to_bdt(1) == Decimal("1.30")
    assert money.format_bdt(12345) == "৳16,048.50"


@pytest.mark.parametrize("text,cents", [("1", 100), ("0", 0), ("12.5", 1250), ("12.50", 1250), ("0.01", 1), ("1000000", 100_000_000)])
def test_parse_usd(text, cents):
    assert money.parse_usd(text) == cents


@pytest.mark.parametrize("bad", ["", "-1", "1.234", "1e3", "abc", "１২", "1,000", " ", "1.", ".5", "10000000", "NaN", "0x10"])
def test_parse_usd_rejects(bad):
    with pytest.raises(money.MoneyError):
        money.parse_usd(bad)


@pytest.mark.parametrize("taka,cents", [("130", 100), ("65", 50), ("129", 99), ("1", 0), ("13000", 10000), ("100.50", 77)])
def test_taka_to_cents_rounds_down(taka, cents):
    assert money.parse_bdt_to_cents(taka) == cents


def test_never_credits_more_than_received():
    for taka in range(1, 2000):
        assert money.cents_to_bdt(money.parse_bdt_to_cents(str(taka))) <= Decimal(taka)


def test_format_usd():
    assert money.format_usd(0) == "$0.00" and money.format_usd(5) == "$0.05"
    assert money.format_usd(123456) == "$1,234.56" and money.format_usd(-250) == "-$2.50"


def test_wallet_has_a_single_balance():
    assert wallet.BUCKETS == ("balance",)
    with pytest.raises(wallet.WalletError):
        wallet.plan_tx(100, -101, None)
    assert wallet.plan_tx(100, -100, None) == (True, 0)


def test_app_settings_reject_junk_and_fall_back():
    assert appconfig._clean("referral_reward_cents", 50) == 50
    for bad in (-1, 10**9, "5", None, True, 1.5):
        assert appconfig._clean("referral_reward_cents", bad) == 0
