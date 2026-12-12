# app/core/security.py
"""Security primitives: player session tokens, rate limiting, staff password hashing.

Player identity is established ONLY by Telegram's signed initData (see telegram_auth.py).
After that check succeeds we issue our own short-lived signed token so the Mini App does not
have to re-send initData on every request.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque

import jwt

from app.config import settings

ALGORITHM = "HS256"
PLAYER_TOKEN_TTL_SECONDS = 12 * 3600


class TokenError(Exception):
    """Token missing, malformed, forged or expired."""


def _secret(secret: str | None) -> str:
    s = secret if secret is not None else settings.jwt_secret
    if len(s) < 32:
        raise RuntimeError("JWT_SECRET must be at least 32 characters")
    return s


def create_player_token(uid: int, *, secret: str | None = None,
                        ttl: int = PLAYER_TOKEN_TTL_SECONDS, now: float | None = None) -> str:
    issued = int(now if now is not None else time.time())
    payload = {"sub": str(uid), "typ": "player", "iat": issued, "exp": issued + ttl,
               "jti": secrets.token_hex(8)}
    return jwt.encode(payload, _secret(secret), algorithm=ALGORITHM)


def decode_player_token(token: str, *, secret: str | None = None) -> int:
    try:
        payload = jwt.decode(token, _secret(secret), algorithms=[ALGORITHM],
                             options={"require": ["exp", "iat", "sub", "typ"]})
        if payload.get("typ") != "player":
            raise TokenError("wrong_token_type")
        return int(payload["sub"])
    except (jwt.PyJWTError, ValueError, TypeError):
        raise TokenError("invalid_token") from None


# ───────────── Rate limiting (in-memory sliding window) ─────────────
class RateLimiter:
    """Per-process limiter. Correct for a single Render instance (the free plan runs one).
    If the app is ever scaled to several instances, move the counters to a shared store."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._last_sweep = time.monotonic()

    def hit(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        """Records an attempt. Returns (allowed, retry_after_seconds)."""
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] >= window_seconds:
                q.popleft()
            if len(q) >= limit:
                return False, max(1, int(window_seconds - (now - q[0])) + 1)
            q.append(now)
            if now - self._last_sweep > 300:
                self._sweep(now, window_seconds)
            return True, 0

    def _sweep(self, now: float, window_seconds: int) -> None:
        stale = [k for k, q in self._hits.items() if not q or now - q[-1] > max(window_seconds, 600)]
        for k in stale:
            del self._hits[k]
        self._last_sweep = now


limiter = RateLimiter()


# ───────────── Staff passwords (scrypt, stdlib only) ─────────────
_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1


def hash_password(password: str) -> str:
    if len(password) < 10:
        raise ValueError("password_too_short")
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=32)
    b64 = lambda b: base64.b64encode(b).decode()
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${b64(salt)}${b64(dk)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, hash_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt, expected = base64.b64decode(salt_b64), base64.b64decode(hash_b64)
        dk = hashlib.scrypt(password.encode(), salt=salt, n=int(n), r=int(r), p=int(p), dklen=len(expected))
        return hmac.compare_digest(dk, expected)
    except (ValueError, TypeError):
        return False
