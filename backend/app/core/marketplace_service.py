"""
Marketplace Service — publishing, subscribing, earnings.

Handles:
- Publishing strategies to marketplace
- Creating subscriptions (free + paid)
- Copying strategies for subscribers
- Creator earnings tracking
- Subscription expiry checking
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from typing import Any

import structlog
from sqlalchemy import select, func, desc, and_, update
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession


_CODE_NAMES = [
    "Alpha", "Apex", "Arc", "Atlas", "Blitz", "Bolt", "Cipher", "Comet",
    "Crest", "Dagger", "Delta", "Echo", "Edge", "Ember", "Falcon", "Flare",
    "Flux", "Forge", "Frost", "Ghost", "Glide", "Hawk", "Helix", "Horizon",
    "Hydra", "Ion", "Jade", "Jet", "Karma", "Keen", "Lance", "Lunar",
    "Lynx", "Magnet", "Matrix", "Nebula", "Nexus", "Nova", "Onyx", "Orbit",
    "Omega", "Phantom", "Photon", "Prism", "Pulse", "Quasar", "Raptor",
    "Razor", "Rogue", "Saber", "Shadow", "Signal", "Spark", "Spectrum",
    "Stealth", "Storm", "Surge", "Swift", "Titan", "Turbo", "Venom",
    "Vertex", "Volt", "Vortex", "Wave", "Zenith", "Zero", "Zephyr",
]


def _auto_title(strategy) -> str:
    """Generate random marketplace title: '{CodeName} {ASSET} {Long/Short}'."""
    code = random.choice(_CODE_NAMES)
    asset = (strategy.asset or "???").upper()
    rules = strategy.rules or {}
    has_long = bool(rules.get("entry_long"))
    has_short = bool(rules.get("entry_short"))
    if has_long and has_short:
        direction = "Long/Short"
    elif has_short:
        direction = "Short"
    else:
        direction = "Long"
    return f"{code} {asset} {direction}"

from app.models.user import User
from app.models.strategy import Strategy
from app.models.subscription import (
    StrategyPricing,
    Subscription,
    CreatorEarnings,
    PRICE_TIERS,
)
from app.config import settings

logger = structlog.get_logger()

SUBSCRIPTION_DURATION_DAYS = 30  # 1 month


# ── Publish ───────────────────────────────────────────────────────


async def publish_strategy(
    session: AsyncSession,
    strategy: Strategy,
    price_tier: str,
    custom_stars: int | None = None,
    public_title: str | None = None,
    description: str | None = None,
) -> StrategyPricing:
    """
    Publish a strategy to the marketplace.

    Args:
        strategy: The strategy to publish.
        price_tier: 'free', 'basic', 'pro', 'premium', 'custom'.
        custom_stars: Stars price if tier is 'custom'.
        public_title: Public-facing title (hides real strategy name).
        description: Marketplace description.

    Returns:
        Created StrategyPricing record.
    """
    # Determine price
    if price_tier == "custom" and custom_stars is not None:
        stars = max(1, custom_stars)
    else:
        stars = PRICE_TIERS.get(price_tier, 0)

    # Generate safe default title if none provided
    if not public_title:
        public_title = _auto_title(strategy)

    # Check if already published
    existing = await session.execute(
        select(StrategyPricing).where(
            StrategyPricing.strategy_id == strategy.id
        )
    )
    pricing = existing.scalar_one_or_none()

    if pricing:
        # Update existing listing
        pricing.price_tier = price_tier
        pricing.price_stars = stars
        pricing.is_listed = True
        if public_title:
            pricing.public_title = public_title
        if description:
            pricing.description = description
    else:
        # Create new listing
        pricing = StrategyPricing(
            strategy_id=strategy.id,
            price_tier=price_tier,
            price_stars=stars,
            public_title=public_title,
            description=description,
            is_listed=True,
        )
        session.add(pricing)

    # Mark strategy as public
    strategy.is_public = True

    await session.commit()
    await session.refresh(pricing)

    logger.info(
        "Strategy published",
        strategy_id=strategy.id,
        tier=price_tier,
        stars=stars,
    )

    return pricing


# ── Marketplace listing ───────────────────────────────────────────


async def get_marketplace_listings(
    session: AsyncSession,
    sort_by: str = "subscribers",
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """
    Get marketplace strategy listings with stats.

    Returns:
        (listings, total_count)
    """
    # Count
    count_q = select(func.count()).select_from(StrategyPricing).where(
        StrategyPricing.is_listed == True  # noqa: E712
    )
    total = (await session.execute(count_q)).scalar() or 0

    # Sort mapping
    sort_col = {
        "subscribers": desc(StrategyPricing.subscriber_count),
        "pnl": desc(StrategyPricing.total_pnl_pct),
        "sharpe": desc(StrategyPricing.sharpe_ratio),
        "newest": desc(StrategyPricing.created_at),
        "price_low": StrategyPricing.price_stars,
        "price_high": desc(StrategyPricing.price_stars),
    }.get(sort_by, desc(StrategyPricing.subscriber_count))

    # Fetch with eager-loaded relationships
    q = (
        select(StrategyPricing)
        .options(
            selectinload(StrategyPricing.strategy).selectinload(Strategy.user),
        )
        .where(StrategyPricing.is_listed == True)  # noqa: E712
        .order_by(sort_col)
        .limit(limit)
        .offset(offset)
    )
    result = await session.execute(q)
    pricings = list(result.scalars().all())

    listings = []
    for p in pricings:
        strat = p.strategy
        if not strat:
            continue

        # Get creator name
        creator = strat.user
        creator_name = creator.public_name if creator else "Unknown"

        listings.append({
            "pricing_id": p.id,
            "strategy_id": strat.id,
            "name": p.public_title or _auto_title(strat),
            "description": p.description or "",
            "asset": strat.asset,
            # Don't expose timeframe/leverage — they reveal strategy details
            "creator_name": creator_name,
            "creator_id": strat.user_id,
            "price_tier": p.price_tier,
            "price_stars": p.price_stars,
            "subscriber_count": p.subscriber_count,
            "total_pnl_pct": p.total_pnl_pct,
            "sharpe_ratio": p.sharpe_ratio,
            "total_trades": p.total_trades,
            "win_rate": p.win_rate,
            "created_at": p.created_at,
        })

    return listings, total


# ── Subscribe ─────────────────────────────────────────────────────


async def create_free_subscription(
    session: AsyncSession,
    subscriber: User,
    pricing: StrategyPricing,
) -> Subscription:
    """Create a free subscription (no payment required)."""
    # Create strategy copy for subscriber
    strategy_copy = await _copy_strategy(session, pricing.strategy, subscriber)

    sub = Subscription(
        subscriber_id=subscriber.id,
        pricing_id=pricing.id,
        strategy_copy_id=strategy_copy.id,
        status="active",
        stars_paid=0,
        expires_at=None,  # Free = never expires
    )
    session.add(sub)

    # Increment subscriber count
    pricing.subscriber_count = (pricing.subscriber_count or 0) + 1

    await session.commit()
    await session.refresh(sub)

    logger.info(
        "Free subscription created",
        subscriber_id=subscriber.id,
        strategy_id=pricing.strategy_id,
    )

    return sub


async def create_paid_subscription(
    session: AsyncSession,
    subscriber: User,
    pricing: StrategyPricing,
    telegram_payment_id: str,
    stars_paid: int,
) -> Subscription:
    """Create a paid subscription after successful Stars payment."""
    # Create strategy copy for subscriber
    strategy_copy = await _copy_strategy(session, pricing.strategy, subscriber)

    expires_at = datetime.now(timezone.utc) + timedelta(days=SUBSCRIPTION_DURATION_DAYS)

    sub = Subscription(
        subscriber_id=subscriber.id,
        pricing_id=pricing.id,
        strategy_copy_id=strategy_copy.id,
        status="active",
        stars_paid=stars_paid,
        telegram_payment_id=telegram_payment_id,
        expires_at=expires_at,
    )
    session.add(sub)

    # Increment subscriber count
    pricing.subscriber_count = (pricing.subscriber_count or 0) + 1

    # Record creator earnings
    creator_id = pricing.strategy.user_id
    creator_share = int(stars_paid * settings.CREATOR_SHARE_PCT / 100)
    platform_share = stars_paid - creator_share

    earning = CreatorEarnings(
        creator_id=creator_id,
        strategy_id=pricing.strategy_id,
        subscription_id=0,  # Will update after commit
        total_stars=stars_paid,
        creator_stars=creator_share,
        platform_stars=platform_share,
        telegram_payment_id=telegram_payment_id,
    )
    session.add(earning)

    await session.commit()

    # Update earning with subscription ID
    earning.subscription_id = sub.id
    await session.commit()
    await session.refresh(sub)

    logger.info(
        "Paid subscription created",
        subscriber_id=subscriber.id,
        strategy_id=pricing.strategy_id,
        stars=stars_paid,
        creator_share=creator_share,
    )

    return sub


async def _copy_strategy(
    session: AsyncSession,
    source: Strategy,
    subscriber: User,
) -> Strategy:
    """Create a copy of a strategy for the subscriber."""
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
    await session.flush()  # Get ID

    return copy


# ── Subscription checks ──────────────────────────────────────────


async def check_expiring_subscriptions(
    session: AsyncSession,
    bot: Any = None,
) -> None:
    """
    Check for subscriptions that are:
    - Expiring within 24h (send reminder)
    - Already expired (pause strategy)
    """
    now = datetime.now(timezone.utc)
    reminder_threshold = now + timedelta(hours=24)

    # 1. Send reminders for subscriptions expiring within 24h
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
        selectinload(Subscription.pricing).selectinload(StrategyPricing.strategy),
    )

    result = await session.execute(reminder_q)
    expiring = list(result.scalars().all())

    for sub in expiring:
        sub.reminder_sent = True

        if bot and sub.subscriber and sub.subscriber.telegram_id:
            strat_name = sub.pricing.strategy.name if sub.pricing and sub.pricing.strategy else "?"
            hours_left = max(0, (sub.expires_at - now).total_seconds() / 3600)

            try:
                await bot.send_message(
                    sub.subscriber.telegram_id,
                    f"⏰ <b>Подписка истекает!</b>\n\n"
                    f"📊 Стратегия: {strat_name}\n"
                    f"⏱ Осталось: {hours_left:.0f}ч\n\n"
                    f"{'Автопродление включено ✅' if sub.auto_renew else 'Автопродление выключено ❌'}\n\n"
                    f"После истечения стратегия будет приостановлена "
                    f"(позиции НЕ закрываются, но новые не открываются).",
                    parse_mode="HTML",
                )
            except Exception as e:
                logger.warning("Failed to send expiry reminder", error=str(e))

    # 2. Expire subscriptions that are past due
    expired_q = select(Subscription).where(
        and_(
            Subscription.status == "active",
            Subscription.expires_at.isnot(None),
            Subscription.expires_at <= now,
        )
    ).options(
        selectinload(Subscription.subscriber),
        selectinload(Subscription.pricing).selectinload(StrategyPricing.strategy),
        selectinload(Subscription.strategy_copy),
    )

    result = await session.execute(expired_q)
    expired = list(result.scalars().all())

    for sub in expired:
        sub.status = "expired"

        # Pause the strategy copy
        if sub.strategy_copy:
            sub.strategy_copy.status = "paused"

        # Decrease subscriber count
        if sub.pricing:
            sub.pricing.subscriber_count = max(
                0, (sub.pricing.subscriber_count or 1) - 1
            )

        if bot and sub.subscriber and sub.subscriber.telegram_id:
            strat_name = sub.pricing.strategy.name if sub.pricing and sub.pricing.strategy else "?"
            try:
                await bot.send_message(
                    sub.subscriber.telegram_id,
                    f"⏳ <b>Подписка истекла</b>\n\n"
                    f"📊 Стратегия: {strat_name}\n"
                    f"Стратегия приостановлена. Открытые позиции НЕ закрыты.\n\n"
                    f"Для продления используйте /marketplace",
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


# ── Creator Earnings ──────────────────────────────────────────────


async def get_creator_earnings(
    session: AsyncSession,
    creator_id: int,
) -> dict[str, Any]:
    """Get total earnings for a creator."""
    result = await session.execute(
        select(
            func.count(CreatorEarnings.id).label("total_payments"),
            func.coalesce(func.sum(CreatorEarnings.total_stars), 0).label("total_stars"),
            func.coalesce(func.sum(CreatorEarnings.creator_stars), 0).label("creator_stars"),
        ).where(CreatorEarnings.creator_id == creator_id)
    )
    row = result.one()

    # Per-strategy breakdown
    breakdown_q = await session.execute(
        select(
            CreatorEarnings.strategy_id,
            func.count(CreatorEarnings.id).label("payments"),
            func.sum(CreatorEarnings.creator_stars).label("earned"),
        )
        .where(CreatorEarnings.creator_id == creator_id)
        .group_by(CreatorEarnings.strategy_id)
    )
    per_strategy = [
        {"strategy_id": r[0], "payments": r[1], "earned_stars": r[2]}
        for r in breakdown_q.all()
    ]

    return {
        "creator_id": creator_id,
        "total_payments": row.total_payments,
        "total_stars_received": row.total_stars,
        "creator_stars_earned": row.creator_stars,
        "per_strategy": per_strategy,
    }


# ── Update marketplace stats ─────────────────────────────────────


async def update_listing_stats(
    session: AsyncSession,
    pricing: StrategyPricing,
) -> None:
    """Update marketplace listing stats from trade history."""
    strategy = pricing.strategy
    if not strategy:
        return

    # Explicitly load trades for this strategy
    from app.models.trade import Trade
    trades_result = await session.execute(
        select(Trade).where(
            Trade.strategy_id == strategy.id,
            Trade.action == "close",
            Trade.pnl.isnot(None),
        )
    )
    closed_trades = list(trades_result.scalars().all())

    if not closed_trades:
        return

    pricing.total_trades = len(closed_trades)
    wins = sum(1 for t in closed_trades if t.pnl > 0)
    pricing.win_rate = round(wins / len(closed_trades) * 100, 1) if closed_trades else 0
    pricing.total_pnl_pct = round(sum(t.pnl_pct for t in closed_trades if t.pnl_pct), 2)

    await session.commit()
