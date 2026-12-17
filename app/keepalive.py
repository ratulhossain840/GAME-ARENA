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


def targets() -> list[str]:
    """Public addresses to call. Render sets RENDER_EXTERNAL_URL itself, so it is used even when WEBAPP_URL differs."""
    urls = []
    for base in (os.environ.get("RENDER_EXTERNAL_URL", ""), settings.webapp_url):
        base = base.strip().rstrip("/")
        if base.startswith("https://") and f"{base}/healthz" not in urls:
            urls.append(f"{base}/healthz")
    return urls


def enabled() -> bool:
    off = os.environ.get("KEEPALIVE", "on").strip().lower() in ("off", "0", "false", "no")
    return (not off) and bool(targets())


async def run() -> None:
    import time

    import httpx

    urls = targets()
    every = interval_seconds()
    log.info("KEEPALIVE ON: calling %s every %s seconds (first call in 30 s)", ", ".join(urls), every)
    fails = 0
    wait = 30
    async with httpx.AsyncClient(timeout=25, follow_redirects=True, headers={"User-Agent": "game-arena-keepalive"}) as client:
        while True:
            await asyncio.sleep(wait)
            wait = every
            for url in urls:
                t0 = time.monotonic()
                try:
                    r = await client.get(url)
                    ms = int((time.monotonic() - t0) * 1000)
                    if r.status_code >= 500:
                        raise RuntimeError(f"status {r.status_code}")
                    log.info("KEEPALIVE ping ok: %s -> %s in %s ms", url, r.status_code, ms)
                    fails = 0
                except asyncio.CancelledError:
                    raise
                except Exception as exc:                          # noqa: BLE001
                    fails += 1
                    log.warning("KEEPALIVE ping FAILED (%s in a row): %s %s", fails, url, type(exc).__name__)


def start() -> "asyncio.Task | None":
    if not enabled():
        log.warning("KEEPALIVE is off: no https WEBAPP_URL / RENDER_EXTERNAL_URL, or KEEPALIVE=off")
        return None
    return asyncio.create_task(run(), name="keepalive")
