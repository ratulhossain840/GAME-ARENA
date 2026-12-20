# app/config.py
"""Central configuration. All secrets come from environment variables only."""
from __future__ import annotations

import os
from dataclasses import dataclass


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    bot_token: str
    bot_username: str
    channel_id: str                  # public channel for automatic posts, e.g. @mychannel (optional)
    webapp_url: str
    jwt_secret: str
    firebase_credentials_json: str   # full service-account JSON as a string (Render env var)
    firebase_credentials_file: str   # or a path to the JSON file (local development)
    initdata_max_age_seconds: int
    staff_session_minutes: int
    upload_max_bytes: int
    imgbb_api_key: str               # imgbb.com API key; screenshots/attachments are uploaded server-side
    gameskinbo_api_key: str          # team-dashboard UID checker; server-side only
    gameskinbo_rpm: int              # requests per minute allowed by your GamesKinbo plan (free plan: 5)
    gameskinbo_regions: str          # comma list; empty = the regions in the provider documentation
    field_encryption_key: str
    admin_bot_token: str             # second bot for the team (alerts + the staff Mini App); optional
    admin_bot_username: str

    @staticmethod
    def load() -> "Settings":
        return Settings(
            bot_token=os.environ.get("BOT_TOKEN", ""),
            bot_username=os.environ.get("BOT_USERNAME", ""),
            channel_id=os.environ.get("CHANNEL_ID", "").strip(),
            webapp_url=os.environ.get("WEBAPP_URL", "").rstrip("/"),
            jwt_secret=os.environ.get("JWT_SECRET", ""),
            firebase_credentials_json=os.environ.get("FIREBASE_CREDENTIALS_JSON", ""),
            firebase_credentials_file=os.environ.get("FIREBASE_CREDENTIALS_FILE", ""),
            initdata_max_age_seconds=_int("INITDATA_MAX_AGE_SECONDS", 3600),
            staff_session_minutes=_int("STAFF_SESSION_MINUTES", 60),
            upload_max_bytes=_int("UPLOAD_MAX_BYTES", 10 * 1024 * 1024),
            imgbb_api_key=os.environ.get("IMGBB_API_KEY", ""),
            gameskinbo_api_key=os.environ.get("GAMESKINBO_API_KEY", ""),
            gameskinbo_rpm=_int("GAMESKINBO_RPM", 5),
            gameskinbo_regions=os.environ.get("GAMESKINBO_REGIONS", ""),
            field_encryption_key=os.environ.get("FIELD_ENCRYPTION_KEY", ""),
            admin_bot_token=os.environ.get("ADMIN_BOT_TOKEN", "").strip(),
            admin_bot_username=os.environ.get("ADMIN_BOT_USERNAME", "").strip().lstrip("@"),
        )

    def validate_for_production(self) -> list[str]:
        """Returns a list of problems; the app refuses to start if any exist."""
        problems = []
        if not self.bot_token:
            problems.append("BOT_TOKEN is not set")
        if len(self.jwt_secret) < 32:
            problems.append("JWT_SECRET must be at least 32 characters")
        if not (self.firebase_credentials_json or self.firebase_credentials_file):
            problems.append("FIREBASE_CREDENTIALS_JSON or FIREBASE_CREDENTIALS_FILE is required")
        if not self.webapp_url.startswith("https://"):
            problems.append("WEBAPP_URL must be an https:// URL")
        return problems


settings = Settings.load()
