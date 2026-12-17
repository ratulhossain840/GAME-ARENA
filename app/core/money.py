# app/core/money.py
"""Money rules in ONE place.

The wallet stores integer US-dollar CENTS (never floats). The exchange rate is fixed in code:
1 USD = 130 BDT. It is deliberately not a setting, so nobody can change it from the dashboard.
Deposits are received in taka or USDT and credited in cents; amounts are rounded DOWN so the
system can never credit more than was received.
"""
from __future__ import annotations

import re
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

BDT_PER_USD = 130
_USD_RE = re.compile(r"^[0-9]{1,7}(\.[0-9]{1,2})?$")
_BDT_RE = re.compile(r"^[0-9]{1,9}(\.[0-9]{1,2})?$")
MAX_CENTS = 100_000_000          # $1,000,000: a sanity ceiling for any single amount


class MoneyError(ValueError):
    pass


def parse_usd(text) -> int:
    """'12.5' -> 1250 cents. Accepts at most 2 decimals; rejects negatives, exponents, junk."""
    s = str(text).strip()
    if not _USD_RE.match(s):
        raise MoneyError("invalid_amount")
    cents = int((Decimal(s) * 100).to_integral_value(ROUND_HALF_UP))
    if cents > MAX_CENTS:
        raise MoneyError("amount_too_large")
    return cents


def parse_bdt_to_cents(text) -> int:
    """Taka received -> cents to credit, rounded DOWN. '130' -> 100."""
    s = str(text).strip()
    if not _BDT_RE.match(s):
        raise MoneyError("invalid_amount")
    cents = int((Decimal(s) * 100 / BDT_PER_USD).to_integral_value(ROUND_DOWN))
    if cents > MAX_CENTS:
        raise MoneyError("amount_too_large")
    return cents


def cents_to_bdt(cents: int) -> Decimal:
    """Exact: every cent is 1.3 taka."""
    return (Decimal(int(cents)) * BDT_PER_USD / 100).quantize(Decimal("0.01"))


# Fixed referral reward. 5 BDT is 3.846 cents, which cannot be stored, so it is 4 cents ($0.04 = 5.20 BDT).
REFERRAL_REWARD_CENTS = 4


def format_usd(cents: int) -> str:
    c = int(cents)
    sign = "-" if c < 0 else ""
    c = abs(c)
    return f"{sign}${c // 100:,}.{c % 100:02d}"


def format_bdt(cents: int) -> str:
    return f"৳{cents_to_bdt(cents):,.2f}"
