import importlib
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.core import security
from app.services import staff

SECRET = "s" * 40
RFC_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"     # ASCII "12345678901234567890", the RFC 6238 test key


# ───────────── 2FA is checked against the official RFC 6238 vectors ─────────────
@pytest.mark.parametrize("t,code", [(59, "287082"), (1111111109, "081804"),
                                    (1234567890, "005924"), (2000000000, "279037")])
def test_totp_matches_rfc6238(t, code):
    assert staff.totp_code(RFC_SECRET, t) == code


def test_totp_allows_one_step_of_clock_drift_only():
    t = 1_700_000_000
    now_code = staff.totp_code(RFC_SECRET, t)
    assert staff.match_totp_step(RFC_SECRET, now_code, t) == t // 30
    assert staff.match_totp_step(RFC_SECRET, staff.totp_code(RFC_SECRET, t - 30), t) == t // 30 - 1
    assert staff.match_totp_step(RFC_SECRET, staff.totp_code(RFC_SECRET, t + 30), t) == t // 30 + 1
    assert staff.match_totp_step(RFC_SECRET, staff.totp_code(RFC_SECRET, t - 90), t) is None


@pytest.mark.parametrize("bad", ["", "12345", "1234567", "abcdef", "১২৩৪৫৬", "000000"])
def test_totp_rejects_malformed_codes(bad):
    assert staff.match_totp_step(RFC_SECRET, bad, 1_700_000_000) is None


def test_totp_accepts_spaces_from_authenticator_apps():
    t = 1_700_000_000
    c = staff.totp_code(RFC_SECRET, t)
    assert staff.match_totp_step(RFC_SECRET, c[:3] + " " + c[3:], t) is not None


def test_new_secrets_are_random_and_valid():
    a, b = staff.new_totp_secret(), staff.new_totp_secret()
    assert a != b and len(a) == 32
    assert len(staff.totp_code(a)) == 6
    assert "GAME%20ARENA" in staff.otpauth_uri(a, "a@b.com") and f"secret={a}" in staff.otpauth_uri(a, "a@b.com")


# ───────────── lockout ─────────────
def test_account_locks_after_five_failures_for_fifteen_minutes():
    now = datetime(2026, 12, 13, tzinfo=timezone.utc)
    failed = 0
    for i in range(4):
        failed, locked = staff.after_failed_login(failed, now)
        assert locked is None and failed == i + 1
    failed, locked = staff.after_failed_login(failed, now)
    assert locked == now + timedelta(minutes=15) and failed == 0


# ───────────── roles ─────────────
def test_permission_matrix():
    h = staff.has_permission
    assert all(h("management", p) for p in ("wallet.adjust", "staff.manage", "audit.read", "anything.else"))
    for role in ("operations", "support", "team"):
        for p in ("wallet.adjust", "staff.manage", "audit.read"):
            assert not h(role, p), f"{role} must not have {p}"
    assert h("support", "tickets.manage") and not h("support", "proofs.review")
    assert h("team", "proofs.review") and h("team", "tickets.reply") and not h("team", "tickets.manage")
    assert h("operations", "tournaments.manage") and h("operations", "notify.send")
    assert not h("support", "tournaments.manage") and not h("team", "notify.send")


def test_unknown_role_has_no_power():
    assert not staff.has_permission("hacker", "tickets.read")
    assert not staff.has_permission("", "overview.read")


# ───────────── tokens: staff and player tokens are not interchangeable ─────────────
def test_staff_token_round_trip_and_tamper():
    t = staff.create_staff_token("abc123", "sess1", 600, secret=SECRET)
    assert staff.decode_staff_token(t, secret=SECRET) == ("abc123", "sess1")
    for bad in (t[:-3] + "xyz", "garbage", staff.create_staff_token("a", "b", -5, secret=SECRET),
                staff.create_staff_token("a", "b", 60, secret="z" * 40)):
        with pytest.raises(staff.StaffError):
            staff.decode_staff_token(bad, secret=SECRET)


def test_player_token_cannot_open_the_dashboard_and_the_reverse():
    player = security.create_player_token(777, secret=SECRET)
    with pytest.raises(staff.StaffError):
        staff.decode_staff_token(player, secret=SECRET)
    st = staff.create_staff_token("abc123", "s1", 600, secret=SECRET)
    with pytest.raises(security.TokenError):
        security.decode_player_token(st, secret=SECRET)


def test_token_without_expiry_or_with_none_algorithm_is_refused():
    no_exp = jwt.encode({"sub": "a", "sid": "b", "typ": "staff", "iat": 1}, SECRET, algorithm="HS256")
    with pytest.raises(staff.StaffError):
        staff.decode_staff_token(no_exp, secret=SECRET)
    unsigned = jwt.encode({"sub": "a", "sid": "b", "typ": "staff", "iat": 1, "exp": 9999999999}, None, algorithm="none")
    with pytest.raises(staff.StaffError):
        staff.decode_staff_token(unsigned, secret=SECRET)


def test_weak_secret_refused():
    with pytest.raises(RuntimeError):
        staff.create_staff_token("a", "b", 60, secret="short")


# ───────────── every module imports and every request model compiles ─────────────
@pytest.mark.parametrize("name", ["staff_auth", "staff_support", "staff_ops", "auth", "tournaments",
                                  "proofs", "referrals", "support", "notifications", "wallet", "staff_players"])
def test_router_modules_import(name):
    importlib.import_module(f"app.routers.{name}")


def test_admin_role_can_only_create_tournaments_and_set_rooms():
    h = staff.has_permission
    assert h("admin", "tournaments.create") and h("admin", "rooms.manage") and h("admin", "tournaments.read")
    for perm in ("users.read", "tournaments.manage", "wallet.adjust", "payments.review", "settings.manage",
                 "proofs.review", "tickets.read", "notify.send", "staff.manage"):
        assert not h("admin", perm), perm
    assert h("operations", "rooms.manage") and h("management", "rooms.manage")
    assert "admin" in staff.ROLES
