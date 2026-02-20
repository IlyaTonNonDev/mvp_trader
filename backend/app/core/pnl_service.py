"""
P&L Tracking Service — realized & unrealized P&L calculations.

Provides:
- Per-strategy P&L stats
- Total user P&L (realized + unrealized)
- Trade history with pagination
- Profile statistics
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import asyncio
import structlog
from sqlalchemy import select, func, desc, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.models.strategy import Strategy
from app.models.trade import Trade
from app.core import hyperliquid as hl

logger = structlog.get_logger()


@dataclass
class StrategyStats:
    """P&L stats for a single strategy."""
    strategy_id: int
    strategy_name: str
    asset: str
    timeframe: str
    status: str
    leverage: int
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    realized_pnl_usd: float = 0.0
    realized_pnl_pct: float = 0.0
    avg_pnl_pct: float = 0.0
    best_trade_pct: float = 0.0
    worst_trade_pct: float = 0.0
    win_rate: float = 0.0
    created_at: datetime | None = None


@dataclass
class UserPnLSummary:
    """Complete P&L summary for a user."""
    user_id: int
    display_name: str

    # Realized (from closed trades)
    total_realized_pnl_usd: float = 0.0
    total_realized_pnl_pct: float = 0.0
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    win_rate: float = 0.0

    # Unrealized (from open positions)
    total_unrealized_pnl_usd: float = 0.0
    open_positions_count: int = 0

    # Combined
    total_pnl_usd: float = 0.0

    # Account
    account_value: float = 0.0
    free_balance: float = 0.0

    # Strategy stats
    active_strategies: int = 0
    total_strategies: int = 0
    strategy_stats: list[StrategyStats] = field(default_factory=list)

    # Best/worst
    best_trade_pnl_pct: float = 0.0
    worst_trade_pnl_pct: float = 0.0
    avg_trade_pnl_pct: float = 0.0

    # Time
    member_since: datetime | None = None


async def get_user_pnl_summary(
    session: AsyncSession,
    user: User,
) -> UserPnLSummary:
    """
    Calculate complete P&L summary for a user.

    Combines:
    - Realized P&L from closed trades (DB)
    - Unrealized P&L from open positions (Hyperliquid API)
    - Strategy-level breakdowns
    """
    summary = UserPnLSummary(
        user_id=user.id,
        display_name=user.public_name,
        member_since=user.created_at,
    )

    # ── 1. Realized P&L from closed trades ──
    closed_trades = await session.execute(
        select(Trade).where(
            and_(
                Trade.user_id == user.id,
                Trade.action == "close",
                Trade.pnl.isnot(None),
            )
        ).order_by(desc(Trade.created_at))
    )
    closed_list = list(closed_trades.scalars().all())

    summary.total_trades = len(closed_list)
    summary.total_realized_pnl_usd = sum(t.pnl for t in closed_list if t.pnl)
    summary.winning_trades = sum(1 for t in closed_list if t.pnl and t.pnl > 0)
    summary.losing_trades = sum(1 for t in closed_list if t.pnl and t.pnl <= 0)
    summary.win_rate = (
        (summary.winning_trades / summary.total_trades * 100)
        if summary.total_trades > 0 else 0.0
    )

    if closed_list:
        pnl_pcts = [t.pnl_pct for t in closed_list if t.pnl_pct is not None]
        if pnl_pcts:
            summary.best_trade_pnl_pct = max(pnl_pcts)
            summary.worst_trade_pnl_pct = min(pnl_pcts)
            summary.avg_trade_pnl_pct = sum(pnl_pcts) / len(pnl_pcts)
            summary.total_realized_pnl_pct = sum(pnl_pcts)

    # ── 2. Unrealized P&L from open positions ──
    if user.wallet:
        try:
            # Run both API calls in parallel for speed
            positions_task = asyncio.to_thread(hl.get_open_positions, user.wallet.address)
            balance_task = asyncio.to_thread(hl.get_balance, user.wallet.address)
            positions, balance = await asyncio.gather(positions_task, balance_task)

            summary.open_positions_count = len(positions)
            summary.total_unrealized_pnl_usd = sum(
                p["unrealized_pnl"] for p in positions
            )
            summary.account_value = balance["account_value"]
            summary.free_balance = balance["free_balance"]
        except Exception as e:
            logger.warning("Failed to fetch live data for PnL", error=str(e))

    # ── 3. Combined P&L ──
    summary.total_pnl_usd = (
        summary.total_realized_pnl_usd + summary.total_unrealized_pnl_usd
    )

    # ── 4. Per-strategy breakdown ──
    strat_result = await session.execute(
        select(Strategy).where(Strategy.user_id == user.id)
    )
    strategies = list(strat_result.scalars().all())
    summary.total_strategies = len(strategies)
    summary.active_strategies = sum(1 for s in strategies if s.status == "active")

    for strat in strategies:
        stat = StrategyStats(
            strategy_id=strat.id,
            strategy_name=strat.name,
            asset=strat.asset,
            timeframe=strat.timeframe,
            status=strat.status,
            leverage=strat.leverage or 1,
            created_at=strat.created_at,
        )

        # Closed trades for this strategy
        strat_trades = [
            t for t in closed_list if t.strategy_id == strat.id
        ]
        stat.total_trades = len(strat_trades)
        stat.winning_trades = sum(1 for t in strat_trades if t.pnl and t.pnl > 0)
        stat.losing_trades = sum(1 for t in strat_trades if t.pnl and t.pnl <= 0)
        stat.realized_pnl_usd = sum(t.pnl for t in strat_trades if t.pnl)
        stat.win_rate = (
            (stat.winning_trades / stat.total_trades * 100)
            if stat.total_trades > 0 else 0.0
        )

        pcts = [t.pnl_pct for t in strat_trades if t.pnl_pct is not None]
        if pcts:
            stat.realized_pnl_pct = sum(pcts)
            stat.avg_pnl_pct = sum(pcts) / len(pcts)
            stat.best_trade_pct = max(pcts)
            stat.worst_trade_pct = min(pcts)

        summary.strategy_stats.append(stat)

    return summary


async def get_user_trades(
    session: AsyncSession,
    user_id: int,
    limit: int = 20,
    offset: int = 0,
    strategy_id: int | None = None,
    action_filter: str | None = None,
) -> tuple[list[Trade], int]:
    """
    Get paginated trade history for a user.

    Returns:
        (trades_list, total_count)
    """
    base_filter = [Trade.user_id == user_id]
    if strategy_id:
        base_filter.append(Trade.strategy_id == strategy_id)
    if action_filter:
        base_filter.append(Trade.action == action_filter)

    # Count
    count_q = select(func.count()).select_from(Trade).where(and_(*base_filter))
    total = (await session.execute(count_q)).scalar() or 0

    # Fetch
    q = (
        select(Trade)
        .where(and_(*base_filter))
        .order_by(desc(Trade.created_at))
        .limit(limit)
        .offset(offset)
    )
    result = await session.execute(q)
    trades = list(result.scalars().all())

    return trades, total
