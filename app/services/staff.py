# app/services/staff.py
"""Private team dashboard: staff accounts, login with optional 2FA, sessions, roles, audit log.

Security design
  * Passwords: scrypt (core/security.py). Unknown e-mail and wrong password take the same time and
    return the same error, so accounts cannot be enumerated.
  * 5 wrong attempts lock the account for 15 minutes.
  * 2FA is standard TOTP (RFC 6238, works with Google Authenticator / Authy). A code can be used
    only once, and the secret is stored encrypted.
  * Sessions are server-side records. The signed token only points at one, so logout, a password
    change or deactivating an account takes effect immediately (within a few seconds of cache).
  * The staff token has its own type and can never be used as a player token, or the reverse.
  * Staff use a Bearer header (not cookies), so classic CSRF does not apply to these endpoints.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
import secrets
import struct
import time
from datetime import datetime, timedelta, timezone

import jwt

from app import db
from app.config import settings
from app.core.security import hash_password, verify_password
from app.services.tournaments import seal, unseal

log = logging.getLogger("game_arena.staff")

PERMISSIONS: dict[str, set[str]] = {
    "management": {"*"},
    "operations": {"overview.read", "users.read", "users.manage", "tournaments.manage", "tournaments.read", "tournaments.create", "rooms.manage", "proofs.review", "players.lookup",
                   "notify.send", "referrals.manage", "tickets.read", "tickets.reply", "tickets.manage"},
    # "admin": creates tournaments and puts the Room ID + password in. Nothing else (no money, no players, no prices later).
    "admin": {"overview.read", "tournaments.read", "tournaments.create", "rooms.manage"},
    "support": {"overview.read", "users.read", "tickets.read", "tickets.reply", "tickets.manage"},
    "team": {"overview.read", "users.read", "tickets.read", "tickets.reply", "proofs.review", "players.lookup"},
}
ROLES = tuple(PERMISSIONS)
# Only "management" (the "*" permission) can: adjust wallets, manage staff accounts, read the audit log,
# and manage the GamesKinbo API settings ("api.manage").

MAX_FAILED_LOGINS = 5
LOCK_MINUTES = 15
MIN_PASSWORD = 12
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$")
_cache: dict[str, tuple[float, dict]] = {}
CACHE_SECONDS = 15


class StaffError(Exception):
    def __init__(self, code: str, http: int = 400):
        super().__init__(code)
        self.code, self.http = code, http


# ───────────── pure helpers (unit tested) ─────────────
def has_permission(role: str, perm: str) -> bool:
    perms = PERMISSIONS.get(role, set())
    return "*" in perms or perm in perms


def after_failed_login(failed: int, now: datetime) -> tuple[int, datetime | None]:
    failed += 1
    if failed >= MAX_FAILED_LOGINS:
        return 0, now + timedelta(minutes=LOCK_MINUTES)
    return failed, None


def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _hotp(key: bytes, counter: int, digits: int = 6) -> str:
    mac = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    off = mac[-1] & 0x0F
    value = (struct.unpack(">I", mac[off:off + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(value).zfill(digits)


def totp_code(secret_b32: str, at: float | None = None, step: int = 30, digits: int = 6) -> str:
    key = base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8), casefold=True)
    return _hotp(key, int((time.time() if at is None else at) // step), digits)


def match_totp_step(secret_b32: str, code: str, at: float | None = None, window: int = 1) -> int | None:
    """Returns the 30-second step the code belongs to, or None. Allows +-1 step of clock drift."""
    code = (code or "").strip().replace(" ", "")
    if not re.fullmatch(r"[0-9]{6}", code):
        return None
    now = time.time() if at is None else at
    found = None
    for w in range(-window, window + 1):
        if hmac.compare_digest(totp_code(secret_b32, now + w * 30), code):
            found = int((now + w * 30) // 30)
    return found


def otpauth_uri(secret: str, email: str) -> str:
    return f"otpauth://totp/GAME%20ARENA:{email}?secret={secret}&issuer=GAME%20ARENA&digits=6&period=30"


def _jwt_secret(secret: str | None) -> str:
    s = secret if secret is not None else settings.jwt_secret
    if len(s) < 32:
        raise RuntimeError("JWT_SECRET must be at least 32 characters")
    return s


def create_staff_token(staff_id: str, session_id: str, ttl_seconds: int, *, secret: str | None = None,
                       now: float | None = None) -> str:
    issued = int(now if now is not None else time.time())
    return jwt.encode({"sub": staff_id, "sid": session_id, "typ": "staff", "iat": issued,
                       "exp": issued + ttl_seconds}, _jwt_secret(secret), algorithm="HS256")


def decode_staff_token(token: str, *, secret: str | None = None) -> tuple[str, str]:
    try:
        p = jwt.decode(token, _jwt_secret(secret), algorithms=["HS256"],
                       options={"require": ["exp", "iat", "sub", "sid", "typ"]})
        if p.get("typ") != "staff":
            raise StaffError("invalid_token", 401)
        return str(p["sub"]), str(p["sid"])
    except jwt.PyJWTError:
        raise StaffError("invalid_token", 401) from None


_dummy: str | None = None


def _dummy_hash() -> str:
    global _dummy
    if _dummy is None:
        _dummy = hash_password(secrets.token_urlsafe(16))
    return _dummy


def _public(staff_id: str, acc: dict, session_id: str | None = None) -> dict:
    return {"id": staff_id, "email": acc["email"], "display_name": acc["display_name"],
            "role": acc["role"], "totp_enabled": bool(acc.get("totp_enabled")), "session_id": session_id}


def _iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


# ───────────── audit log ─────────────
def audit(staff: dict | None, action: str, target_type: str | None = None, target_id: str | None = None,
          detail: dict | None = None, ip: str | None = None) -> None:
    """Called BEFORE a sensitive action runs: if the log cannot be written, the action does not happen.
    Never put passwords, tokens or message bodies in `detail`."""
    from firebase_admin import firestore

    db.get_db().collection(db.AUDIT_LOGS).add({
        "staff_id": staff["id"] if staff else None, "staff_email": staff["email"] if staff else None,
        "role": staff["role"] if staff else None, "action": action, "target_type": target_type,
        "target_id": target_id, "detail": detail or {}, "ip": ip, "created_at": firestore.SERVER_TIMESTAMP})


def list_audit(limit: int = 50, before: datetime | None = None) -> list[dict]:
    from google.cloud.firestore import Query

    q = db.get_db().collection(db.AUDIT_LOGS).order_by("created_at", direction=Query.DESCENDING)
    if before is not None:
        q = q.start_after({"created_at": before})
    out = []
    for s in q.limit(min(limit, 200)).stream():
        d = s.to_dict()
        d["id"], d["created_at"] = s.id, _iso(d.get("created_at"))
        out.append(d)
    return out


# ───────────── accounts ─────────────
def _find_by_email(email: str):
    docs = list(db.get_db().collection(db.STAFF_ACCOUNTS).where("email", "==", email).limit(1).stream())
    return docs[0] if docs else None


def create_account(email: str, name: str, role: str, password: str) -> str:
    email = (email or "").strip().lower()
    if not _EMAIL.match(email):
        raise StaffError("invalid_email")
    if role not in ROLES:
        raise StaffError("invalid_role")
    if not 2 <= len((name or "").strip()) <= 60:
        raise StaffError("invalid_name")
    if len(password or "") < MIN_PASSWORD:
        raise StaffError("password_too_short")
    if _find_by_email(email):
        raise StaffError("email_already_exists", 409)
    from firebase_admin import firestore

    ref = db.get_db().collection(db.STAFF_ACCOUNTS).document()
    ref.set({"email": email, "display_name": name.strip(), "role": role,
             "password_hash": hash_password(password), "totp_enabled": False, "is_active": True,
             "failed_logins": 0, "locked_until": None, "totp_last_step": 0,
             "created_at": firestore.SERVER_TIMESTAMP})
    return ref.id


def bootstrap_first_account(email: str, password: str, name: str = "Owner") -> bool:
    """For owners without a computer: creates the first management account at start-up, ONLY when
    no staff account exists at all. Returns True when it created one. Remove the two environment
    variables afterwards; they are ignored once any account exists."""
    if next(iter(db.get_db().collection(db.STAFF_ACCOUNTS).limit(1).stream()), None) is not None:
        return False
    create_account(email, name, "management", password)
    return True


def list_accounts() -> list[dict]:
    out = []
    for s in db.get_db().collection(db.STAFF_ACCOUNTS).limit(200).stream():
        d = s.to_dict()
        out.append({"id": s.id, "email": d["email"], "display_name": d["display_name"], "role": d["role"],
                    "is_active": d.get("is_active", True), "totp_enabled": bool(d.get("totp_enabled")),
                    "telegram_id": d.get("telegram_id"),
                    "locked": bool(d.get("locked_until") and d["locked_until"] > datetime.now(timezone.utc))})
    out.sort(key=lambda x: (x["role"] != "management", x["display_name"].lower()))
    return out


def assignees() -> list[dict]:
    return [{"id": a["id"], "display_name": a["display_name"], "role": a["role"]}
            for a in list_accounts() if a["is_active"] and has_permission(a["role"], "tickets.reply")]


def update_account(target_id: str, acting_id: str, role: str | None, is_active: bool | None,
                   telegram_id: int | None = None, clear_telegram: bool = False) -> dict:
    if target_id == acting_id and (role is not None or is_active is not None):
        raise StaffError("cannot_change_own_account", 409)
    fs = db.get_db()
    ref = fs.collection(db.STAFF_ACCOUNTS).document(target_id)
    snap = ref.get()
    if not snap.exists:
        raise StaffError("staff_not_found", 404)
    acc = snap.to_dict()
    upd = {}
    if role is not None:
        if role not in ROLES:
            raise StaffError("invalid_role")
        upd["role"] = role
    if is_active is not None:
        upd["is_active"] = is_active
    if clear_telegram:
        upd["telegram_id"] = None
    elif telegram_id is not None:
        if isinstance(telegram_id, bool) or not 10_000 <= telegram_id <= 9_999_999_999_999:
            raise StaffError("invalid_telegram_id")
        taken = next(iter(db.get_db().collection(db.STAFF_ACCOUNTS).where("telegram_id", "==", telegram_id).limit(2).stream()), None)
        if taken is not None and taken.id != target_id:
            raise StaffError("telegram_id_in_use", 409)
        upd["telegram_id"] = telegram_id
    losing_manager = acc["role"] == "management" and (upd.get("role", "management") != "management"
                                                      or upd.get("is_active", True) is False)
    if losing_manager:
        managers = [a for a in list_accounts() if a["role"] == "management" and a["is_active"]]
        if len(managers) <= 1:
            raise StaffError("last_management_account", 409)
    if upd:
        ref.update(upd)
    if is_active is False:
        revoke_all_sessions(target_id)
    _cache.clear()
    return {"id": target_id, **upd}


# ───────────── sessions and login ─────────────
def revoke_all_sessions(staff_id: str) -> None:
    q = (db.get_db().collection(db.STAFF_SESSIONS).where("staff_id", "==", staff_id)
         .where("revoked", "==", False).limit(100))
    for s in q.stream():
        s.reference.update({"revoked": True})
    _cache.clear()


def _failed(ref, acc: dict, ip: str | None) -> None:
    now = datetime.now(timezone.utc)
    failed, locked_until = after_failed_login(int(acc.get("failed_logins", 0)), now)
    ref.update({"failed_logins": failed, "locked_until": locked_until})
    audit({"id": ref.id, "email": acc["email"], "role": acc["role"]},
          "staff.login_failed", "staff", ref.id, {"locked": bool(locked_until)}, ip)
    raise StaffError("account_locked" if locked_until else "invalid_credentials", 423 if locked_until else 401)


def login(email: str, password: str, code: str | None, ip: str | None) -> dict:
    from firebase_admin import firestore

    email = (email or "").strip().lower()
    found = _find_by_email(email)
    if found is None or not found.to_dict().get("is_active", True):
        verify_password(password or "", _dummy_hash())                # same cost as a real check
        audit(None, "staff.login_failed", "email", None, {"reason": "unknown_or_inactive"}, ip)
        raise StaffError("invalid_credentials", 401)
    ref, acc = found.reference, found.to_dict()
    now = datetime.now(timezone.utc)
    if acc.get("locked_until") and acc["locked_until"] > now:
        raise StaffError("account_locked", 423)
    if not verify_password(password or "", acc["password_hash"]):
        _failed(ref, acc, ip)
    if acc.get("totp_enabled"):
        if not code:
            raise StaffError("totp_required", 401)                    # password was right: not a failure
        step = match_totp_step(unseal(acc["totp_secret_enc"]), code)
        if step is None or step <= int(acc.get("totp_last_step", 0)):  # wrong, or the same code reused
            _failed(ref, acc, ip)
        ref.update({"totp_last_step": step})

    return _start_session(ref, acc, ip, "staff.login")


def _start_session(ref, acc: dict, ip: str | None, audit_action: str, detail: dict | None = None) -> dict:
    from firebase_admin import firestore

    now = datetime.now(timezone.utc)
    ttl = settings.staff_session_minutes * 60
    sref = db.get_db().collection(db.STAFF_SESSIONS).document()
    expires = now + timedelta(seconds=ttl)
    sref.set({"staff_id": ref.id, "created_at": firestore.SERVER_TIMESTAMP, "expires_at": expires,
              "revoked": False, "ip": ip})
    ref.update({"failed_logins": 0, "locked_until": None, "last_login_at": firestore.SERVER_TIMESTAMP})
    staff = _public(ref.id, acc, sref.id)
    audit(staff, audit_action, "staff", ref.id, detail or {}, ip)
    return {"token": create_staff_token(ref.id, sref.id, ttl), "expires_at": expires.isoformat(), "staff": staff}


def login_telegram(tg_id: int, owner_ids: list[int], ip: str | None) -> dict:
    """Sign-in from the Admin bot's Mini App. The caller has ALREADY verified Telegram's signature.
    Allowed when (a) a staff account has this telegram_id, or (b) the id is in ADMIN_TELEGRAM_IDS
    (the owner) - then the first active management account is used. Telegram itself is the second
    factor here, so no password/2FA is asked."""
    coll = db.get_db().collection(db.STAFF_ACCOUNTS)
    hit = next(iter(coll.where("telegram_id", "==", tg_id).limit(1).stream()), None)
    if hit is not None and not hit.to_dict().get("is_active", True):
        hit = None
    if hit is None and tg_id in owner_ids:
        for s in coll.where("role", "==", "management").limit(20).stream():
            if s.to_dict().get("is_active", True):
                hit = s
                break
        if hit is None:
            raise StaffError("no_staff_account", 409)
    if hit is None:
        audit(None, "staff.telegram_login_denied", "telegram", str(tg_id), {}, ip)
        raise StaffError("not_authorized", 403)
    return _start_session(hit.reference, hit.to_dict(), ip, "staff.login_telegram", {"telegram_id": tg_id})


def authenticate_token(token: str) -> dict:
    staff_id, sid = decode_staff_token(token)
    hit = _cache.get(sid)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    fs = db.get_db()
    s = fs.collection(db.STAFF_SESSIONS).document(sid).get()
    if not s.exists:
        raise StaffError("invalid_token", 401)
    sess = s.to_dict()
    if sess.get("staff_id") != staff_id or sess.get("revoked") or sess["expires_at"] <= datetime.now(timezone.utc):
        raise StaffError("session_expired", 401)
    a = fs.collection(db.STAFF_ACCOUNTS).document(staff_id).get()
    if not a.exists or not a.to_dict().get("is_active", True):
        raise StaffError("invalid_token", 401)
    staff = _public(staff_id, a.to_dict(), sid)
    _cache[sid] = (time.monotonic() + CACHE_SECONDS, staff)
    return staff


def logout(session_id: str) -> None:
    db.get_db().collection(db.STAFF_SESSIONS).document(session_id).update({"revoked": True})
    _cache.pop(session_id, None)


# ───────────── password and 2FA ─────────────
def _account(staff_id: str):
    ref = db.get_db().collection(db.STAFF_ACCOUNTS).document(staff_id)
    return ref, ref.get().to_dict()


def change_password(staff_id: str, old: str, new: str) -> None:
    ref, acc = _account(staff_id)
    if not verify_password(old or "", acc["password_hash"]):
        raise StaffError("invalid_credentials", 401)
    if len(new or "") < MIN_PASSWORD or new == old:
        raise StaffError("password_too_short" if len(new or "") < MIN_PASSWORD else "password_unchanged")
    ref.update({"password_hash": hash_password(new)})
    revoke_all_sessions(staff_id)                                      # everyone signs in again


def setup_2fa(staff_id: str) -> dict:
    ref, acc = _account(staff_id)
    if acc.get("totp_enabled"):
        raise StaffError("2fa_already_enabled", 409)
    secret = new_totp_secret()
    ref.update({"totp_pending_enc": seal(secret)})
    return {"secret": secret, "otpauth_uri": otpauth_uri(secret, acc["email"])}


def enable_2fa(staff_id: str, code: str) -> None:
    ref, acc = _account(staff_id)
    if not acc.get("totp_pending_enc"):
        raise StaffError("2fa_not_started", 409)
    step = match_totp_step(unseal(acc["totp_pending_enc"]), code)
    if step is None:
        raise StaffError("invalid_code", 400)
    from google.cloud.firestore import DELETE_FIELD
    ref.update({"totp_secret_enc": acc["totp_pending_enc"], "totp_enabled": True,
                "totp_last_step": step, "totp_pending_enc": DELETE_FIELD})


def disable_2fa(staff_id: str, password: str, code: str) -> None:
    ref, acc = _account(staff_id)
    if not acc.get("totp_enabled"):
        raise StaffError("2fa_not_enabled", 409)
    if not verify_password(password or "", acc["password_hash"]) or \
            match_totp_step(unseal(acc["totp_secret_enc"]), code) is None:
        raise StaffError("invalid_credentials", 401)
    from google.cloud.firestore import DELETE_FIELD
    ref.update({"totp_enabled": False, "totp_secret_enc": DELETE_FIELD})
    _cache.clear()
