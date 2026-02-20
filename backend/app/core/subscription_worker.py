"""
Subscription Worker — periodic check for expiring/expired subscriptions.

Runs as a background task alongside the trading engine.
Checks every 15 minutes for:
- Subscriptions expiring within 24h (sends reminder)
- Expired subscriptions (pauses strategy)
"""

from __future__ import annotations

import asyncio
from typing import Any

import structlog

from app.db.session import async_session_factory
from app.core.subscription_service import check_expiring_subscriptions

logger = structlog.get_logger()

CHECK_INTERVAL = 900  # 15 minutes
_running = False


async def subscription_check_loop(bot: Any = None) -> None:
    """Main loop — checks subscriptions periodically."""
    global _running
    _running = True

    logger.info("Subscription worker started")

    # Wait for startup
    await asyncio.sleep(30)

    while _running:
        try:
            async with async_session_factory() as session:
                await check_expiring_subscriptions(session, bot)
        except Exception as e:
            logger.error("Subscription check error", error=str(e), exc_info=True)

        await asyncio.sleep(CHECK_INTERVAL)

    logger.info("Subscription worker stopped")


def stop_subscription_worker() -> None:
    """Stop the subscription worker."""
    global _running
    _running = False
