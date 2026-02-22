"""
Telegram Bot instance and startup.

The bot runs alongside FastAPI in the same process via asyncio.
"""

from __future__ import annotations

import structlog
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand
from app.config import settings
from app.bot.handlers import start, settings as settings_handlers, portfolio, strategy, payments, profile
from app.bot.middleware import DbSessionMiddleware

logger = structlog.get_logger()

# ── Bot menu commands (visible when user types "/") ──────────────
# Сокращённое меню: остальные команды работают по вводу, см. /help.
BOT_COMMANDS = [
    BotCommand(command="start", description="Главное меню"),
    BotCommand(command="help", description="Справка"),
    BotCommand(command="wallet", description="Кошелёк"),
    BotCommand(command="mystrategy", description="Стратегии"),
    BotCommand(command="profile", description="Профиль"),
    BotCommand(command="volatility", description="Волатильные активы по ТФ"),
]


def create_bot() -> Bot | None:
    """Create Bot instance. Returns None if token is not configured."""
    if not settings.TELEGRAM_BOT_TOKEN:
        logger.warning("TELEGRAM_BOT_TOKEN is not set, bot will not start")
        return None

    return Bot(
        token=settings.TELEGRAM_BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )


def create_dispatcher() -> Dispatcher:
    """Create Dispatcher with all routers registered."""
    dp = Dispatcher()

    # Register middleware
    dp.message.middleware(DbSessionMiddleware())
    dp.callback_query.middleware(DbSessionMiddleware())

    # Register routers (settings first so FSM state handlers get priority)
    dp.include_router(settings_handlers.router)
    dp.include_router(start.router)
    dp.include_router(portfolio.router)
    dp.include_router(profile.router)
    dp.include_router(strategy.router)
    dp.include_router(payments.router)

    return dp


async def start_bot_polling(bot: Bot, dp: Dispatcher) -> None:
    """
    Start bot polling. Called from FastAPI lifespan.

    This runs as a background asyncio task alongside FastAPI.
    """
    logger.info("Starting Telegram bot polling...")
    try:
        # Register commands menu (visible when user types "/")
        await bot.set_my_commands(BOT_COMMANDS)
        logger.info("Bot commands menu registered", count=len(BOT_COMMANDS))
        await dp.start_polling(bot)
    except Exception as e:
        logger.error("Bot polling error", error=str(e))
        raise


async def stop_bot_polling(bot: Bot, dp: Dispatcher) -> None:
    """Stop bot polling gracefully."""
    logger.info("Stopping Telegram bot polling...")
    await dp.stop_polling()
    await bot.session.close()


async def start_bot_webhook(
    bot: Bot,
    dp: Dispatcher,
    webhook_url: str,
    secret_token: str,
) -> None:
    """Configure Telegram webhook and bot commands."""
    logger.info("Starting Telegram bot webhook", url=webhook_url)
    try:
        await bot.set_my_commands(BOT_COMMANDS)
        await bot.set_webhook(
            url=webhook_url,
            secret_token=secret_token,
            drop_pending_updates=True,
        )
    except Exception as e:
        logger.error("Bot webhook setup error", error=str(e))
        raise


async def stop_bot_webhook(bot: Bot) -> None:
    """Remove Telegram webhook and close session."""
    logger.info("Stopping Telegram bot webhook")
    await bot.delete_webhook(drop_pending_updates=True)
    await bot.session.close()
