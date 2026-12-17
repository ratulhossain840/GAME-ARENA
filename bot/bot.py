# bot/bot.py
"""Telegram bot: /start, the Open GAME ARENA button, block detection, and the worker that
delivers queued notifications (support replies, tournament reminders, bonuses, alerts).

The bot runs by WEBHOOK inside the same process as the API, so a free Render service that has gone
to sleep is woken by Telegram's first request. Queued notifications are sent by a background
worker that is only alive while the service is awake: keep it awake with a free uptime pinger on
/healthz (see README).
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import re

from fastapi import APIRouter, Header, HTTPException, Request
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (BotCommand, ChatMemberUpdated, InlineKeyboardButton, InlineKeyboardMarkup,
                           Message, MenuButtonWebApp, Update, WebAppInfo)

from app import db
from app.config import settings
from app.services import channel, notifications, tournaments

log = logging.getLogger("game_arena.bot")

WORKER_POLL_SECONDS = 20     # 4,320 Firestore reads/day when idle, inside the free 50,000/day
_REF = re.compile(r"^ref_[A-Z2-9]{4,16}$")

WELCOME = (
    "<b>GAME ARENA-তে স্বাগতম</b>\n\n"
    "নিচের বোতাম চেপে অ্যাপ খুলুন। ফ্রি ফায়ার টুর্নামেন্টে অংশ নিন এখানেই।\n\n"
    "<i>Welcome to GAME ARENA. Tap the button below to open the app and join Free Fire tournaments.</i>"
)
HELP = (
    "<b>সাহায্য / Help</b>\n\n"
    "/start - অ্যাপ খুলুন / Open the app\n"
    "/support - সাপোর্ট সেন্টার / Support Center\n\n"
    "টিকেট খুলতে অ্যাপের ভেতরে সাপোর্ট অংশে যান। আপনার টিকেটের উত্তর এখানেই জানানো হবে।\n"
    "<i>Open a ticket from the Support section inside the app. Replies will be announced here.</i>"
)

bot: Bot | None = None
dp = Dispatcher()
router_tg = Router()
dp.include_router(router_tg)
router = APIRouter()                       # FastAPI router holding the webhook endpoint
_worker: asyncio.Task | None = None


def webhook_secret() -> str:
    """Derived from JWT_SECRET so no extra setting is needed. Telegram echoes it in a header."""
    return hashlib.sha256(("ga-webhook:" + settings.jwt_secret).encode()).hexdigest()[:48]


def get_bot() -> Bot:
    global bot
    if bot is None:
        bot = Bot(token=settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    return bot


def channel_url() -> str | None:
    """Public link of the team channel: CHANNEL_URL if set, else made from CHANNEL_ID=@name."""
    import os

    url = os.environ.get("CHANNEL_URL", "").strip()
    if url.startswith("https://t.me/"):
        return url
    cid = settings.channel_id
    return f"https://t.me/{cid[1:]}" if cid.startswith("@") and len(cid) > 3 else None


def _keyboard() -> InlineKeyboardMarkup:
    base = settings.webapp_url
    rows = [
        [InlineKeyboardButton(text="GAME ARENA খুলুন", web_app=WebAppInfo(url=base))],
        [InlineKeyboardButton(text="সাপোর্ট সেন্টার", web_app=WebAppInfo(url=f"{base}/#/support"))],
    ]
    link = channel_url()
    if link:
        rows.append([InlineKeyboardButton(text="📢 চ্যানেলে জয়েন করুন", url=link)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ───────────── Firestore bookkeeping (blocking, run in a thread) ─────────────
def _record_start(tg_id: int, payload: str | None) -> None:
    from firebase_admin import firestore

    fs = db.get_db()
    user_ref = fs.collection(db.USERS).document(str(tg_id))
    is_new = not user_ref.get().exists
    if not is_new:
        user_ref.update({"bot_started": True, "bot_blocked": False})
    fs.collection(db.BOT_CONTACTS).document(str(tg_id)).set(
        {"started": True, "blocked": False, "updated_at": firestore.SERVER_TIMESTAMP}, merge=True)
    # A referral is accepted only for accounts that do not exist yet, and the first link wins.
    if is_new and payload and _REF.match(payload.upper()):
        pending = fs.collection(db.PENDING_REFERRALS).document(str(tg_id))
        if not pending.get().exists:
            pending.set({"code": payload[4:].upper(), "created_at": firestore.SERVER_TIMESTAMP})


def _set_blocked(tg_id: int, blocked: bool) -> None:
    fs = db.get_db()
    ref = fs.collection(db.USERS).document(str(tg_id))
    if ref.get().exists:
        ref.update({"bot_blocked": blocked})
    fs.collection(db.BOT_CONTACTS).document(str(tg_id)).set({"blocked": blocked}, merge=True)


# ───────────── handlers ─────────────
@router_tg.message(CommandStart(), F.chat.type == "private")
async def on_start(message: Message, command: CommandObject) -> None:
    try:
        await asyncio.to_thread(_record_start, message.from_user.id, command.args)
    except Exception:                                            # noqa: BLE001
        log.exception("Could not record /start")                 # the welcome message still goes out
    await message.answer(WELCOME, reply_markup=_keyboard())


@router_tg.message(Command("help"), F.chat.type == "private")
async def on_help(message: Message) -> None:
    await message.answer(HELP, reply_markup=_keyboard())


@router_tg.message(Command("support"), F.chat.type == "private")
async def on_support(message: Message) -> None:
    await message.answer("সাপোর্ট সেন্টার খুলতে নিচের বোতাম চাপুন।\n<i>Tap below to open the Support Center.</i>",
                         reply_markup=_keyboard())


@router_tg.my_chat_member()
async def on_member_update(event: ChatMemberUpdated) -> None:
    """Telegram tells us when a user blocks or unblocks the bot."""
    if event.chat.type != "private":
        return
    blocked = str(getattr(event.new_chat_member.status, "value", event.new_chat_member.status)) in ("kicked", "left")
    try:
        await asyncio.to_thread(_set_blocked, event.from_user.id, blocked)
    except Exception:                                            # noqa: BLE001
        log.exception("Could not update block state")


# ───────────── webhook endpoint ─────────────
@router.post("/telegram/webhook", include_in_schema=False)
async def webhook(request: Request, x_telegram_bot_api_secret_token: str = Header(default="")):
    if not hmac.compare_digest(x_telegram_bot_api_secret_token, webhook_secret()):
        raise HTTPException(403, "forbidden")
    data = await request.json()
    update = Update.model_validate(data, context={"bot": get_bot()})
    await dp.feed_update(get_bot(), update)
    return {"ok": True}


# ───────────── notification worker ─────────────
async def _notification_worker() -> None:
    loop = asyncio.get_running_loop()
    b = get_bot()
    tick = 0

    def send(tg_id: int, text: str) -> None:
        # Runs in a worker thread; the original exception type is re-raised for deliver_due().
        asyncio.run_coroutine_threadsafe(b.send_message(tg_id, text), loop).result(timeout=25)

    def send_channel(chat_id: str, text: str) -> None:
        kb = None
        if settings.bot_username:
            kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🎮 GAME ARENA খুলুন", url=f"https://t.me/{settings.bot_username}")]])
        asyncio.run_coroutine_threadsafe(
            b.send_message(chat_id, text, reply_markup=kb, disable_web_page_preview=True), loop).result(timeout=25)

    while True:
        try:
            counts = await asyncio.to_thread(notifications.deliver_due, send, 100)
            posted = await asyncio.to_thread(channel.deliver_due, send_channel)
            if any(posted.values()):
                log.info("Channel posts: %s", posted)
            tick += 1
            if tick % 3 == 0:                                    # about once a minute
                await asyncio.to_thread(tournaments.reminder_sweep)
            if any(counts.values()):
                log.info("Notification delivery: %s", counts)
        except asyncio.CancelledError:
            raise
        except Exception:                                        # noqa: BLE001
            log.exception("Notification worker error")
        await asyncio.sleep(WORKER_POLL_SECONDS)


# ───────────── lifecycle ─────────────
async def start() -> None:
    global _worker
    b = get_bot()
    try:
        await b.set_webhook(
            url=f"{settings.webapp_url}/telegram/webhook", secret_token=webhook_secret(),
            allowed_updates=["message", "my_chat_member"], drop_pending_updates=False)
        await b.set_my_commands([BotCommand(command="start", description="অ্যাপ খুলুন / Open app"),
                                 BotCommand(command="support", description="সাপোর্ট / Support"),
                                 BotCommand(command="help", description="সাহায্য / Help")])
        await b.set_chat_menu_button(menu_button=MenuButtonWebApp(
            text="GAME ARENA", web_app=WebAppInfo(url=settings.webapp_url)))
    except Exception:                                            # noqa: BLE001
        log.exception("Telegram setup failed (check BOT_TOKEN and WEBAPP_URL)")
    _worker = asyncio.create_task(_notification_worker(), name="notification-worker")


async def stop() -> None:
    global _worker
    if _worker:
        _worker.cancel()
        try:
            await _worker
        except asyncio.CancelledError:
            pass
        _worker = None
    if bot is not None:
        await bot.session.close()
