# app/deps.py
"""FastAPI dependencies: client IP, rate limits, and the authenticated player."""
from __future__ import annotations

import threading
import time

from fastapi import Depends, Header, HTTPException, Request

from app import db
from app.core.security import TokenError, decode_player_token, limiter

# Firestore's free plan allows 50,000 reads/day. Re-reading the user document on every API call
# would burn that quickly, so the account status is cached briefly. A ban takes effect within
# USER_CACHE_SECONDS, or immediately when staff code calls invalidate_user().
USER_CACHE_SECONDS = 30
_cache: dict[int, tuple[float, dict]] = {}
_cache_lock = threading.Lock()


def invalidate_user(uid: int) -> None:
    with _cache_lock:
        _cache.pop(uid, None)


def client_ip(request: Request) -> str:
    """Render terminates TLS and forwards the caller in X-Forwarded-For.
    This value is only used for pre-login rate limiting; once a player is authenticated,
    limits are keyed by Telegram user ID, so a spoofed header cannot bypass those."""
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[0].strip()[:64]
    return request.client.host if request.client else "unknown"


def rate_limit_ip(name: str, limit: int, window_seconds: int):
    def _dep(request: Request) -> None:
        ok, retry = limiter.hit(f"{name}:ip:{client_ip(request)}", limit, window_seconds)
        if not ok:
            raise HTTPException(429, "too_many_requests", headers={"Retry-After": str(retry)})
    return _dep


def _load_user(authorization: str) -> dict:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "not_authenticated")
    try:
        uid = decode_player_token(token.strip())
    except TokenError:
        raise HTTPException(401, "invalid_token") from None

    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get(uid)
        if hit and hit[0] > now:
            user = hit[1]
        else:
            user = None
    if user is None:
        snap = db.get_db().collection(db.USERS).document(str(uid)).get()
        if not snap.exists:
            raise HTTPException(401, "unknown_user")
        user = snap.to_dict()
        with _cache_lock:
            _cache[uid] = (now + USER_CACHE_SECONDS, user)

    return user


def current_user(authorization: str = Header(default="")) -> dict:
    """The logged-in player. A banned or suspended account is refused everywhere except Support."""
    user = _load_user(authorization)
    if user.get("status") != "active":
        raise HTTPException(403, f"account_{user.get('status', 'blocked')}")
    return user


def current_user_any_status(authorization: str = Header(default="")) -> dict:
    """Same, but a banned/suspended player is let through. Used ONLY for Support, so they can still ask for help."""
    return _load_user(authorization)


def rate_limit_user(name: str, limit: int, window_seconds: int, allow_inactive: bool = False):
    getter = current_user_any_status if allow_inactive else current_user

    def _dep(user: dict = Depends(getter)) -> dict:
        ok, retry = limiter.hit(f"{name}:u:{user['uid']}", limit, window_seconds)
        if not ok:
            raise HTTPException(429, "too_many_requests", headers={"Retry-After": str(retry)})
        return user
    return _dep
