"""Main entry point for TG_X_STOREZBOT (Account Store TG edition)."""
import asyncio
import logging
import os

import certifi
from aiohttp import web
from aiogram import BaseMiddleware, Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, CallbackQuery, Message

import child_manager
import config
import db
import lzt
import receiver_db
from handlers import admin, deposit, features, home, receiver, reseller, store
from utils import check_force_join, esc

os.environ["SSL_CERT_FILE"] = certifi.where()
os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()

logging.basicConfig(level=logging.INFO)


class GuardMiddleware(BaseMiddleware):
    """Auto-register users, keep names synced, enforce bans, maintenance, and force-join."""

    async def __call__(self, handler, event, data):
        u = getattr(event, "from_user", None)
        if u and not u.is_bot:
            row, is_new = db.upsert_user(u.id, u.full_name, u.username or "")
            if is_new:
                for aid in db.get_all_admin_ids():
                    try:
                        await data["bot"].send_message(
                            aid,
                            f"👤 <b>New User Started Bot</b>\n"
                            f"• <b>Name:</b> {esc(u.full_name)}\n"
                            f"• <b>Username:</b> @{esc(u.username or 'N/A')}\n"
                            f"• <b>ID:</b> <code>{u.id}</code>",
                            parse_mode="HTML",
                        )
                    except Exception:
                        continue

            if not db.is_admin(u.id):
                if row.get("is_banned"):
                    if isinstance(event, CallbackQuery):
                        try:
                            await event.answer("🚫 You are banned from using this bot.", show_alert=True)
                        except Exception:
                            pass
                    elif isinstance(event, Message):
                        await event.answer("🚫 You are banned from using this bot.")
                    return

                if db.get_setting("maintenance", False):
                    if isinstance(event, CallbackQuery):
                        try:
                            await event.answer("🔧 Bot is under maintenance. Try again soon!", show_alert=True)
                        except Exception:
                            pass
                    elif isinstance(event, Message):
                        await event.answer("🔧 Bot is under maintenance. Try again soon!")
                    return

                chs = db.get_setting("force_channels", []) or []
                if chs:
                    if isinstance(event, CallbackQuery) and event.data == "verify_join":
                        return await handler(event, data)
                    if not await check_force_join(data["bot"], u.id, chs):
                        text, kb = home.build_join_prompt(db.get_user_lang(u.id))
                        if isinstance(event, CallbackQuery):
                            try:
                                await event.answer("❌ Please join our channels first!", show_alert=True)
                            except Exception:
                                pass
                            try:
                                await event.message.answer(text, reply_markup=kb, parse_mode="HTML")
                            except Exception:
                                pass
                        elif isinstance(event, Message):
                            await event.answer(text, reply_markup=kb, parse_mode="HTML")
                        return

        return await handler(event, data)


async def start_health_server():
    if not config.PORT:
        return None
    app = web.Application()

    async def health(_req):
        return web.json_response({"ok": True, "bot": config.BOT_TITLE})

    app.router.add_get("/", health)
    app.router.add_get("/health", health)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", config.PORT)
    await site.start()
    print(f"[bot] Health server listening on port {config.PORT}")
    return runner


async def main() -> None:
    health_runner = await start_health_server()
    db.init_db()
    receiver_db.init_db()

    bot = Bot(config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp.message.outer_middleware(GuardMiddleware())
    dp.callback_query.outer_middleware(GuardMiddleware())

    # Global /cancel first, then admin so FSM prompts always win
    for r in (receiver.cancel_router, admin.router, deposit.router, features.router, reseller.router, store.router, receiver.router, home.router):
        dp.include_router(r)

    try:
        await bot.delete_webhook(drop_pending_updates=False)
        me = await bot.get_me()
        lzt.set_bot_id(me.id)
        features.set_bot_username(me.username or "")
        try:
            await bot.set_my_commands([
                BotCommand(command="start", description="🏠 Start"),
                BotCommand(command="sell", description="📥 Sell an account"),
                BotCommand(command="rates", description="💵 Rate list"),
                BotCommand(command="listings", description="📋 My listings"),
                BotCommand(command="wallet", description="👛 My wallet"),
                BotCommand(command="claim", description="💸 Withdraw my balance"),
                BotCommand(command="how", description="❓ How it works"),
                BotCommand(command="cancel", description="❌ Cancel current action"),
                BotCommand(command="buy", description="🛒 Buy Premium Accounts"),
                BotCommand(command="vip", description="👑 VIP Club & Discounts"),
                BotCommand(command="orders", description="📦 My Orders"),
                BotCommand(command="tickets", description="🎫 My Support Tickets"),
                BotCommand(command="top", description="🏆 Top Users Leaderboard"),
                BotCommand(command="refer", description="🤝 Refer & Earn"),
                BotCommand(command="admin", description="⚙️ Admin Panel"),
            ])
        except Exception:
            pass
        if config.ALLOWED_BOT_ID and me.id != config.ALLOWED_BOT_ID:
            print(f"[bot] WARNING: Running bot ID {me.id} does not match ALLOWED_BOT_ID {config.ALLOWED_BOT_ID}. Server 2 API locked.")
        if me.first_name != config.BOT_TITLE:
            try:
                await bot.set_my_name(name=config.BOT_TITLE)
            except Exception as e:
                print(f"[bot] set_my_name skipped: {e}")
        await child_manager.start_all_active()
        print(f"[bot] @{me.username} ({config.BOT_TITLE}) is running. Owner: {config.OWNER_ID}, Admins: {config.ADMIN_IDS}, Child bots: {child_manager.running_count()}")
        await dp.start_polling(bot)
    finally:
        await child_manager.stop_all()
        if health_runner:
            await health_runner.cleanup()
        await lzt.close_session()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
