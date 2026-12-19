# bot/admin_bot.py
"""The team's own Telegram bot (ADMIN_BOT_TOKEN).

  * Opens the staff panel as a Telegram Mini App ("Menu" button and /panel) - no Chrome, no password.
  * Pushes team alerts: new deposit, withdraw request, match join, result proof, support message.
  * /myid tells anybody their own Telegram ID, so the owner can put it in ADMIN_TELEGRAM_IDS.

It is separate from the player bot, so players never see team alerts. Like the player bot it runs by
webhook inside the same process; it is optional - without ADMIN_BOT_TOKEN nothing here starts.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging

from fastapi import APIRouter, Header, HTTPException, Request
from aiogram import Bot, Dispatcher, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.types import (BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, MenuButtonWebApp,
                           Message, Update, WebAppInfo)

from app.config import settings
from app.services import staff_events

log = logging.getLogger("game_arena.admin_bot")

ALERT_POLL_SECONDS = 30      # about 2,900 Firestore reads/day when nothing happens (free plan: 50,000/day)

bot: Bot | None = None
dp = Dispatcher()
router_tg = Router()
dp.include_router(router_tg)
router = APIRouter()
_worker: asyncio.Task | None = None


def enabled() -> bool:
    return bool(settings.admin_bot_token and settings.webapp_url.startswith("https://"))


def webhook_secret() -> str:
    return hashlib.sha256(("ga-admin-webhook:" + settings.jwt_secret).encode()).hexdigest()[:48]


def get_bot() -> Bot:
    global bot
    if bot is None:
        bot = Bot(token=settings.admin_bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    return bot


def panel_url(page: str = "") -> str:
    return f"{settings.webapp_url}/staff/" + (f"#/{page}" if page else "")


def panel_keyboard(page: str = "") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📋 টিম প্যানেল খুলুন", web_app=WebAppInfo(url=panel_url(page)))]])


def is_team_member(tg_id: int) -> bool:
    return any(i == tg_id for i, _role in staff_events._recipients())      # noqa: SLF001


WELCOME = (
    "<b>GAME ARENA — টিম বট</b>\n\n"
    "এখানে ডিপোজিট, উইথড্র, ম্যাচে জয়েন, রেজাল্ট প্রুফ ও সাপোর্ট মেসেজের অ্যালার্ট পাবেন।\n"
    "নিচের বোতামে চাপলেই টিম প্যানেল টেলিগ্রামের ভেতরেই খুলবে।"
)


@router_tg.message(Command("start", "panel"))
async def on_start(message: Message) -> None:
    uid = message.from_user.id
    if message.chat.type != "private":
        return
    ok = await asyncio.to_thread(is_team_member, uid)
    if ok:
        await message.answer(WELCOME, reply_markup=panel_keyboard())
    else:
        await message.answer(
            "এই বটটি শুধু GAME ARENA টিমের জন্য।\n"
            f"আপনার টেলিগ্রাম আইডি: <code>{uid}</code>\n"
            "টিমে যোগ দিতে চাইলে এই আইডিটি মালিককে দিন।")


@router_tg.message(Command("myid"))
async def on_myid(message: Message) -> None:
    if message.chat.type == "private":
        await message.answer(f"আপনার টেলিগ্রাম আইডি: <code>{message.from_user.id}</code>")


@router.post("/telegram/admin-webhook", include_in_schema=False)
async def webhook(request: Request, x_telegram_bot_api_secret_token: str = Header(default="")):
    if not enabled() or not hmac.compare_digest(x_telegram_bot_api_secret_token, webhook_secret()):
        raise HTTPException(403, "forbidden")
    update = Update.model_validate(await request.json(), context={"bot": get_bot()})
    await dp.feed_update(get_bot(), update)
    return {"ok": True}


async def _alert_worker() -> None:
    loop = asyncio.get_running_loop()
    b = get_bot()

    def send(tg_id: int, text: str, page: str) -> None:
        asyncio.run_coroutine_threadsafe(
            b.send_message(tg_id, text, reply_markup=panel_keyboard(page), disable_web_page_preview=True), loop).result(timeout=25)

    while True:
        try:
            res = await asyncio.to_thread(staff_events.deliver_due, send)
            if res["messages"] or res["errors"]:
                log.info("Team alerts: %s", res)
        except asyncio.CancelledError:
            raise
        except Exception:                                        # noqa: BLE001
            log.exception("Team alert worker error")
        await asyncio.sleep(ALERT_POLL_SECONDS)


async def start() -> None:
    global _worker
    if not enabled():
        return
    b = get_bot()
    try:
        await b.set_webhook(url=f"{settings.webapp_url}/telegram/admin-webhook", secret_token=webhook_secret(),
                            allowed_updates=["message"], drop_pending_updates=False)
        await b.set_my_commands([BotCommand(command="panel", description="টিম প্যানেল খুলুন"),
                                 BotCommand(command="myid", description="আমার টেলিগ্রাম আইডি")])
        await b.set_chat_menu_button(menu_button=MenuButtonWebApp(text="টিম প্যানেল", web_app=WebAppInfo(url=panel_url())))
    except Exception:                                            # noqa: BLE001
        log.exception("Admin bot setup failed (check ADMIN_BOT_TOKEN and WEBAPP_URL)")
    _worker = asyncio.create_task(_alert_worker(), name="admin-alert-worker")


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
