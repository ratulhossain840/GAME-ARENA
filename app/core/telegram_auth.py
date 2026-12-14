# app/core/telegram_auth.py
"""Server-side validation of Telegram WebApp initData.

Never trust identity sent by the client: the only accepted proof is the HMAC
signature Telegram produces with the bot token.
Spec: https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl


class InitDataError(ValueError):
    """Raised when initData is missing, malformed, forged or expired."""


@dataclass(frozen=True)
class TelegramUser:
    id: int
    first_name: str
    last_name: str | None
    username: str | None
    language_code: str | None
    photo_url: str | None
    auth_date: int


def validate_init_data(
    init_data: str,
    bot_token: str,
    max_age_seconds: int = 3600,
    now: float | None = None,
) -> TelegramUser:
    if not init_data or not bot_token:
        raise InitDataError("missing_init_data")
    if len(init_data) > 4096:
        raise InitDataError("init_data_too_large")

    pairs = dict(parse_qsl(init_data, keep_blank_values=True, strict_parsing=False))
    received_hash = pairs.pop("hash", None)
    if not received_hash:
        raise InitDataError("missing_hash")

    data_check_string = "\n".join(f"{k}={pairs[k]}" for k in sorted(pairs))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(expected, received_hash):
        raise InitDataError("bad_signature")

    try:
        auth_date = int(pairs.get("auth_date", ""))
    except ValueError:
        raise InitDataError("bad_auth_date")
    current = now if now is not None else time.time()
    if auth_date > current + 60:
        raise InitDataError("auth_date_in_future")
    if current - auth_date > max_age_seconds:
        raise InitDataError("expired")

    try:
        user = json.loads(pairs.get("user", ""))
        uid = int(user["id"])
    except (ValueError, KeyError, TypeError):
        raise InitDataError("bad_user")

    return TelegramUser(
        id=uid,
        first_name=str(user.get("first_name") or "")[:128],
        last_name=(str(user["last_name"])[:128] if user.get("last_name") else None),
        username=(str(user["username"])[:64] if user.get("username") else None),
        language_code=user.get("language_code"),
        photo_url=user.get("photo_url"),
        auth_date=auth_date,
  )
