# app/main.py
"""GAME ARENA API entry point.  Run:  uvicorn app.main:app --host 0.0.0.0 --port $PORT"""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app import keepalive
from app.config import settings
from app.routers import (auth, notifications, payments, proofs, referrals, staff_auth, staff_ops, staff_payments, staff_players,
                         staff_support, support, tournaments, wallet)
from bot import admin_bot, bot as tg_bot
from app.services.wallet import WalletError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("game_arena")

IS_PROD = os.environ.get("GA_ENV", "development") == "production"
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


@asynccontextmanager
async def lifespan(_: FastAPI):
    if IS_PROD:
        problems = settings.validate_for_production()
        if problems:
            # Refuse to start with a weak or missing configuration.
            raise RuntimeError("Invalid production configuration: " + "; ".join(problems))
        from app import db
        db.get_db()  # fail fast if the Firebase credentials are wrong
    have_db = bool(settings.firebase_credentials_json or settings.firebase_credentials_file)
    if have_db:
        if settings.bot_token and settings.webapp_url.startswith("https://"):
            await tg_bot.start()
        await admin_bot.start()
    boot_email, boot_pw = os.environ.get("BOOTSTRAP_ADMIN_EMAIL", ""), os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", "")
    if have_db and boot_email and boot_pw:
        from starlette.concurrency import run_in_threadpool
        from app.services import staff as staffsvc
        try:
            if await run_in_threadpool(staffsvc.bootstrap_first_account, boot_email, boot_pw):
                logging.getLogger("game_arena").warning("First management account created. Delete BOOTSTRAP_ADMIN_* from the environment now.")
        except Exception as e:                                   # noqa: BLE001
            logging.getLogger("game_arena").error("Bootstrap account failed: %s", getattr(e, "code", type(e).__name__))
    keep = keepalive.start()
    yield
    if keep:
        keep.cancel()
    if have_db:
        await tg_bot.stop()
        await admin_bot.stop()


app = FastAPI(
    title="GAME ARENA API", version="1.0.0", lifespan=lifespan,
    docs_url=None if IS_PROD else "/docs", redoc_url=None,
    openapi_url=None if IS_PROD else "/openapi.json",
)

_host = urlparse(settings.webapp_url).netloc
_TELEGRAM_FRAMES = "https://web.telegram.org https://webk.telegram.org https://webz.telegram.org https://*.telegram.org"
_CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self' https://telegram.org",
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src 'self' https://fonts.gstatic.com data:",
    "img-src 'self' data: https://i.ibb.co https://*.ibb.co https://t.me https://*.telegram.org https://*.telesco.pe https://*.cdn-telegram.org",
    f"connect-src 'self' wss://{_host}" if _host else "connect-src 'self'",
    "base-uri 'none'", "form-action 'self'", "object-src 'none'",
])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    # Both the player Mini App and the team panel (opened from the Admin bot) are shown inside Telegram.
    frame = f"frame-ancestors {_TELEGRAM_FRAMES}"
    response.headers["Content-Security-Policy"] = f"{_CSP}; {frame}"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    elif path.endswith((".js", ".css", ".html", ".svg", ".webp")) or path in ("/", "/staff/", "/staff"):
        response.headers["Cache-Control"] = "no-cache"      # always re-check, so a new deploy shows up at once (304 when unchanged)
    return response


@app.exception_handler(WalletError)
async def wallet_error_handler(_: Request, exc: WalletError):
    status = 409 if exc.code == "insufficient_balance" else 400
    return JSONResponse({"detail": exc.code}, status_code=status)


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    # Log the traceback server-side; never leak internals (or secrets) to the client.
    log.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse({"detail": "server_error"}, status_code=500)


@app.api_route("/healthz", methods=["GET", "HEAD"], include_in_schema=False)   # outside monitors often use HEAD
def healthz():
    return {"status": "ok"}


app.include_router(auth.router)
app.include_router(wallet.router)
app.include_router(support.router)
app.include_router(notifications.router)
app.include_router(tournaments.router)
app.include_router(proofs.router)
app.include_router(referrals.router)
app.include_router(staff_auth.router)
app.include_router(staff_support.router)
app.include_router(staff_ops.router)
app.include_router(staff_players.router)
app.include_router(staff_payments.router)
app.include_router(payments.router)
app.include_router(tg_bot.router)
app.include_router(admin_bot.router)
# Next: the Mini App and team dashboard front-end files in /frontend.

# Static Mini App frontend (added in the frontend batches). Mounted last so API routes win.
if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
