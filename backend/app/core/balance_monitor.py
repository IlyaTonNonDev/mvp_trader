"""
Balance monitor — notifies users when their Hyperliquid main account balance increases.

For API-key wallets only (wallet.address = main account on HL).
Periodically fetches account_value from HL; if it increased by at least MIN_DEPOSIT_INCREASE_USD,
sends a Telegram message "Пополнение обнаружено!" and updates last_balance_usd.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import TYPE_CHECKING

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import (
    settings,
    BALANCE_CHECK_INTERVAL_SECONDS,
    MIN_DEPOSIT_INCREASE_USD,
)
from app.models.user import User
from app.models.wallet import Wallet
from app.core.hyperliquid import get_balance
from app.db.session import async_session_factory

if TYPE_CHECKING:
    from aiogram import Bot

logger = structlog.get_logger()

_running = False


async def balance_check_loop(bot: "Bot" | None = None) -> None:
    """Check HL balances for api_key wallets and notify on increase."""
    global _running
    _running = True
    logger.info("Balance monitor started (HL deposit notifications)")

    await asyncio.sleep(60)  # wait after startup

    while _running:
        try:
            async with async_session_factory() as session:
                await _check_balances(session, bot)
        except Exception as e:
            logger.error("Balance monitor error", error=str(e), exc_info=True)

        await asyncio.sleep(BALANCE_CHECK_INTERVAL_SECONDS)

    logger.info("Balance monitor stopped")


async def _check_balances(session: AsyncSession, bot: "Bot" | None) -> None:
    """For each api_key wallet, fetch HL balance and notify if increased."""
    result = await session.execute(
        select(Wallet, User).join(User, Wallet.user_id == User.id).where(
            Wallet.wallet_type == "api_key"
        )
    )
    rows = result.all()

    for wallet, user in rows:
        try:
            balance_data = await asyncio.to_thread(get_balance, wallet.address)
            current = balance_data.get("account_value") or 0.0
        except Exception as e:
            logger.warning(
                "Failed to get balance",
                wallet_id=wallet.id,
                address_short=wallet.address[:10],
                error=str(e),
            )
            continue

        prev = getattr(wallet, "last_balance_usd", None)
        wallet.last_balance_usd = float(current)
        wallet.last_balance_checked_at = datetime.now(timezone.utc)

        if prev is not None and current > prev and (current - prev) >= MIN_DEPOSIT_INCREASE_USD:
            increase = current - prev
            if bot and user.telegram_id:
                try:
                    await bot.send_message(
                        user.telegram_id,
                        "✅ <b>Пополнение обнаружено!</b>\n\n"
                        f"💰 Зачислено: <b>+${increase:.2f}</b>\n"
                        f"📊 Текущий баланс: <b>${current:.2f}</b>",
                        parse_mode="HTML",
                    )
                    logger.info(
                        "Deposit notification sent",
                        user_id=user.id,
                        telegram_id=user.telegram_id,
                        increase_usd=round(increase, 2),
                        new_balance_usd=round(current, 2),
                    )
                except Exception as e:
                    logger.error(
                        "Failed to send deposit notification",
                        user_id=user.id,
                        error=str(e),
                    )

        # first run: just store balance, no notification
        await session.commit()


def stop_balance_monitor() -> None:
    """Stop the balance monitor loop."""
    global _running
    _running = False
