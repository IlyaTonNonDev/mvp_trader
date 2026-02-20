"""
Engine Worker — background asyncio loop that processes active strategies.

Runs as a background task alongside FastAPI and the Telegram bot.
Checks each active strategy on its own schedule (based on timeframe).

No Celery needed — simple asyncio loop with per-strategy timers.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.session import async_session_factory
from app.models.user import User
from app.models.strategy import Strategy
from app.models.wallet import Wallet
from app.core.trading_engine import process_strategy, get_check_interval
from app.core.risk_on_service import run_risk_on_for_user

logger = structlog.get_logger()

# Track last check time per strategy
_last_checked: dict[int, float] = {}

# Global flag to stop the worker
_running = False


async def engine_loop(bot: Any = None) -> None:
    """
    Main engine loop — runs forever, checking active strategies.

    Each strategy is checked at intervals matching its timeframe:
    - 1m strategies → every 60s
    - 1h strategies → every 3600s (with some buffer)
    - 4h strategies → every 14400s

    Uses a single loop that wakes up every 30s and checks which
    strategies are due for evaluation.
    """
    global _running
    _running = True

    logger.info("Trading engine worker started")

    # Wait for system to fully start up
    await asyncio.sleep(10)

    while _running:
        try:
            await _process_due_strategies(bot)
        except Exception as e:
            logger.error("Engine loop error", error=str(e), exc_info=True)

        # Sleep 30s between checks
        await asyncio.sleep(30)

    logger.info("Trading engine worker stopped")


async def _process_due_strategies(bot: Any = None) -> None:
    """Check and process strategies that are due for evaluation."""
    now = time.time()

    async with async_session_factory() as session:
        # Fetch all active strategies with their users and wallets
        result = await session.execute(
            select(Strategy)
            .where(Strategy.status == "active")
            .options(selectinload(Strategy.user))
        )
        strategies = result.scalars().all()

        if not strategies:
            return

        for strategy in strategies:
            strategy_id = strategy.id
            interval = get_check_interval(strategy.timeframe)

            # Add some jitter to avoid all strategies checking at once
            # Check at 80% of the interval to not miss signals
            check_interval = max(interval * 0.8, 30)

            last = _last_checked.get(strategy_id, 0)
            if now - last < check_interval:
                continue  # Not due yet

            _last_checked[strategy_id] = now

            # Get user's wallet
            user = strategy.user
            if not user:
                continue

            wallet_result = await session.execute(
                select(Wallet).where(Wallet.user_id == user.id)
            )
            wallet = wallet_result.scalar_one_or_none()

            if not wallet:
                logger.warning(
                    "No wallet for strategy",
                    strategy_id=strategy_id,
                    user_id=user.id,
                )
                continue

            # Process strategy
            try:
                action_result = await process_strategy(
                    strategy=strategy,
                    user=user,
                    wallet=wallet,
                    session=session,
                    bot=bot,
                )

                if action_result.get("action") not in ("none",):
                    logger.info(
                        "Strategy action",
                        strategy_id=strategy_id,
                        action=action_result.get("action"),
                        side=action_result.get("side"),
                        error=action_result.get("error"),
                    )

            except Exception as e:
                logger.error(
                    "Strategy processing failed",
                    strategy_id=strategy_id,
                    error=str(e),
                    exc_info=True,
                )

        # Risk-on: for users with risk_on_enabled, open one position on exceptional days (once per day)
        await _run_risk_on_for_eligible_users(session, bot)


async def _run_risk_on_for_eligible_users(session: AsyncSession, bot: Any = None) -> None:
    """Run Risk-on for all users who have it enabled and have a wallet."""
    result = await session.execute(
        select(User).where(User.risk_on_enabled == True)  # noqa: E712
    )
    users = result.scalars().all()
    for user in users:
        wallet_result = await session.execute(
            select(Wallet).where(Wallet.user_id == user.id)
        )
        wallet = wallet_result.scalar_one_or_none()
        if not wallet:
            continue
        try:
            await run_risk_on_for_user(session, user, wallet, bot=bot)
        except Exception as e:
            logger.error(
                "Risk-on failed for user",
                user_id=user.id,
                error=str(e),
                exc_info=True,
            )


def stop_engine() -> None:
    """Signal the engine loop to stop."""
    global _running
    _running = False
    logger.info("Trading engine stop requested")


def reset_strategy_timer(strategy_id: int) -> None:
    """Reset the timer for a strategy (forces immediate re-check)."""
    _last_checked.pop(strategy_id, None)


def get_engine_status() -> dict[str, Any]:
    """Get current engine status."""
    return {
        "running": _running,
        "tracked_strategies": len(_last_checked),
        "last_checked": {
            sid: time.time() - ts
            for sid, ts in _last_checked.items()
        },
    }
