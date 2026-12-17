# app/keepalive.py
"""Keeps the Render free service awake.

Render's free plan puts a service to sleep after about 15 minutes without incoming web traffic. This task
calls the service's own public address (WEBAPP_URL + /healthz) every KEEPALIVE_SECONDS (default 300 = 5
minutes). That request comes in through Render's public router, so it counts as traffic.

Limit: this only works while the service is running. It cannot wake a service that is already asleep, or
bring it back after a deploy or restart. For that, ALSO add a free outside monitor (UptimeRobot) that calls
the same address every 5 minutes.
"""
from __future__ import annotations

import asyncio
import logging
import os

from app.config import settings

log = logging.getLogger("game_arena.keepalive")
MIN_SECONDS, MAX_SECONDS, DEFAULT_SECONDS = 60, 600, 300


def interval_seconds() -> int:
    """Seconds between calls. Env KEEPALIVE_SECONDS, kept between 1 and 10 minutes (Render sleeps at 15)."""
    try:
        v = int(os.environ.get("KEEPALIVE_SECONDS", DEFAULT_SECONDS))
    except ValueError:
        v = DEFAULT_SECONDS
    return max(MIN_SECONDS, min(MAX_SECONDS, v))


def enabled() -> bool:
    off = os.environ.get("KEEPALIVE", "on").strip().lower() in ("off", "0", "false", "no")
    return (not off) and settings.webapp_url.startswith("https://")


async def run() -> None:
    import httpx

    url = f"{settings.webapp_url}/healthz"
    every = interval_seconds()
    log.info("Keep-alive on: calling %s every %s seconds", url, every)
    fails = 0
    async with httpx.AsyncClient(timeout=20, follow_redirects=True, headers={"User-Agent": "game-arena-keepalive"}) as client:
        while True:
            await asyncio.sleep(every)
            try:
                r = await client.get(url)
                if r.status_code >= 500:
                    raise RuntimeError(f"status {r.status_code}")
                if fails:
                    log.info("Keep-alive recovered after %s failed calls", fails)
                fails = 0
            except asyncio.CancelledError:
                raise
            except Exception as exc:                              # noqa: BLE001
                fails += 1
                if fails in (1, 5) or fails % 50 == 0:
                    log.warning("Keep-alive call failed (%s): %s", fails, type(exc).__name__)


def start() -> "asyncio.Task | None":
    return asyncio.create_task(run(), name="keepalive") if enabled() else None
