"""
Subscription Service — подписка на стратегию на 30 дней (пока бесплатно).

- Создание бесплатной подписки на свою или встроенную стратегию.
- Проверка истекающих/истёкших подписок (напоминание, пауза стратегии).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import structlog
from sqlalchemy import select, and_
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.models.strategy import Strategy
from app.models.subscription import Subscription

logger = structlog.get_logger()

SUBSCRIPTION_DURATION_DAYS = 30


async def create_free_subscription_for_strategy(
    session: AsyncSession,
    subscriber: User,
    strategy: Strategy,
) -> Subscription:
    """
    Оформить подписку на стратегию на 30 дней (бесплатно).

    Если стратегия своя (strategy.user_id == subscriber.id) — подписка на неё же,
    strategy_copy_id = strategy.id. Если чужая/встроенная — создаётся копия.
    """
    expires_at = datetime.now(timezone.utc) + timedelta(days=SUBSCRIPTION_DURATION_DAYS)

    if strategy.user_id == subscriber.id:
        # Своя стратегия: подписка на неё же, копия не создаём
        strategy_copy_id = strategy.id
        strategy.status = "active"
    else:
        copy = await _copy_strategy(session, strategy, subscriber)
        strategy_copy_id = copy.id

    sub = Subscription(
        subscriber_id=subscriber.id,
        source_strategy_id=strategy.id,
        strategy_copy_id=strategy_copy_id,
        status="active",
        subscription_type="free",
        expires_at=expires_at,
        stars_paid=0,
    )
    session.add(sub)
    await session.commit()
    await session.refresh(sub)

    logger.info(
        "Free subscription created",
        subscriber_id=subscriber.id,
        strategy_id=strategy.id,
        expires_at=expires_at.isoformat(),
    )
    return sub


async def _copy_strategy(
    session: AsyncSession,
    source: Strategy,
    subscriber: User,
) -> Strategy:
    """Создать копию стратегии для подписчика (для чужих/встроенных стратегий)."""
    copy = Strategy(
        user_id=subscriber.id,
        name=f"{source.name} (подписка)",
        description=source.description,
        asset=source.asset,
        timeframe=source.timeframe,
        leverage=source.leverage,
        position_size_pct=source.position_size_pct,
        rules=source.rules,
        risk=source.risk,
        status="active",
        is_public=False,
        source_strategy_id=source.id,
    )
    session.add(copy)
    await session.flush()
    return copy


async def check_expiring_subscriptions(
    session: AsyncSession,
    bot: Any = None,
) -> None:
    """
    Проверить подписки: напомнить за 24ч до истечения; истёкшие — приостановить стратегию.
    """
    now = datetime.now(timezone.utc)
    reminder_threshold = now + timedelta(hours=24)

    # Напоминания: истекают в течение 24ч
    reminder_q = select(Subscription).where(
        and_(
            Subscription.status == "active",
            Subscription.expires_at.isnot(None),
            Subscription.expires_at <= reminder_threshold,
            Subscription.expires_at > now,
            Subscription.reminder_sent == False,  # noqa: E712
        )
    ).options(
        selectinload(Subscription.subscriber),
        selectinload(Subscription.strategy_copy),
        selectinload(Subscription.source_strategy),
    )
    result = await session.execute(reminder_q)
    expiring = list(result.scalars().all())

    for sub in expiring:
        sub.reminder_sent = True
        strat_name = _subscription_strategy_name(sub)
        if bot and sub.subscriber and sub.subscriber.telegram_id:
            hours_left = max(0, (sub.expires_at - now).total_seconds() / 3600)
            try:
                await bot.send_message(
                    sub.subscriber.telegram_id,
                    f"⏰ <b>Подписка истекает!</b>\n\n"
                    f"📊 Стратегия: {strat_name}\n"
                    f"⏱ Осталось: {hours_left:.0f}ч\n\n"
                    f"После истечения стратегия будет приостановлена.",
                    parse_mode="HTML",
                )
            except Exception as e:
                logger.warning("Failed to send expiry reminder", error=str(e))

    # Истёкшие: пауза стратегии
    expired_q = select(Subscription).where(
        and_(
            Subscription.status == "active",
            Subscription.expires_at.isnot(None),
            Subscription.expires_at <= now,
        )
    ).options(
        selectinload(Subscription.subscriber),
        selectinload(Subscription.strategy_copy),
        selectinload(Subscription.source_strategy),
    )
    result = await session.execute(expired_q)
    expired = list(result.scalars().all())

    for sub in expired:
        sub.status = "expired"
        if sub.strategy_copy:
            sub.strategy_copy.status = "paused"
        if bot and sub.subscriber and sub.subscriber.telegram_id:
            strat_name = _subscription_strategy_name(sub)
            try:
                await bot.send_message(
                    sub.subscriber.telegram_id,
                    f"⏳ <b>Подписка истекла</b>\n\n"
                    f"📊 Стратегия: {strat_name}\n"
                    f"Стратегия приостановлена. Открытые позиции не закрыты.",
                    parse_mode="HTML",
                )
            except Exception as e:
                logger.warning("Failed to send expiry notice", error=str(e))

    if expiring or expired:
        await session.commit()
        logger.info(
            "Subscription check done",
            reminders_sent=len(expiring),
            expired=len(expired),
        )


def _subscription_strategy_name(sub: Subscription) -> str:
    """Название стратегии для подписки (из копии или источника)."""
    if sub.strategy_copy:
        return sub.strategy_copy.name or "?"
    if sub.source_strategy:
        return sub.source_strategy.name or "?"
    return "?"
