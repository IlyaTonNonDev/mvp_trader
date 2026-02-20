"""
User Profile & Trades API endpoints.

GET /api/users/{user_id}/profile — public profile + P&L + strategy stats
GET /api/users/{user_id}/trades — paginated trade history
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.db.session import async_session_factory
from app.models.user import User
from app.models.wallet import Wallet
from app.models.strategy import Strategy
from app.core.pnl_service import get_user_pnl_summary, get_user_trades

from sqlalchemy import select
from sqlalchemy.orm import selectinload

router = APIRouter(prefix="/api/users", tags=["users"])


# ── Response schemas ──────────────────────────────────────────────


class StrategyStatsResponse(BaseModel):
    """Strategy-level P&L stats."""
    strategy_id: int
    strategy_name: str
    asset: str
    timeframe: str
    status: str
    leverage: int
    total_trades: int
    winning_trades: int
    losing_trades: int
    realized_pnl_usd: float
    realized_pnl_pct: float
    avg_pnl_pct: float
    best_trade_pct: float
    worst_trade_pct: float
    win_rate: float


class ProfileResponse(BaseModel):
    """User profile with P&L summary."""
    user_id: int
    display_name: str
    bio: Optional[str] = None
    avatar_url: Optional[str] = None
    member_since: Optional[str] = None

    # P&L
    total_realized_pnl_usd: float
    total_unrealized_pnl_usd: float
    total_pnl_usd: float
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    best_trade_pnl_pct: float
    worst_trade_pnl_pct: float
    avg_trade_pnl_pct: float

    # Account
    account_value: float
    free_balance: float
    open_positions_count: int

    # Strategies
    active_strategies: int
    total_strategies: int
    strategy_stats: list[StrategyStatsResponse]


class TradeResponse(BaseModel):
    """Single trade record."""
    id: int
    strategy_id: Optional[int]
    strategy_name: Optional[str] = None
    asset: str
    side: str
    action: str
    size: float
    entry_price: Optional[float]
    exit_price: Optional[float]
    pnl_usd: Optional[float]
    pnl_pct: Optional[float]
    leverage: int
    hl_status: Optional[str]
    created_at: str


class TradesListResponse(BaseModel):
    """Paginated trade list."""
    trades: list[TradeResponse]
    total: int
    limit: int
    offset: int


# ── Endpoints ─────────────────────────────────────────────────────


@router.get("/{user_id}/profile", response_model=ProfileResponse)
async def get_user_profile(user_id: int):
    """Get user profile with P&L summary."""
    async with async_session_factory() as session:
        result = await session.execute(
            select(User)
            .options(
                selectinload(User.wallet),
                selectinload(User.strategies),
                selectinload(User.trades),
            )
            .where(User.id == user_id)
        )
        user = result.scalar_one_or_none()

        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        summary = await get_user_pnl_summary(session, user)

        return ProfileResponse(
            user_id=user.id,
            display_name=user.public_name,
            bio=user.bio,
            avatar_url=user.avatar_url,
            member_since=user.created_at.isoformat() if user.created_at else None,
            total_realized_pnl_usd=round(summary.total_realized_pnl_usd, 2),
            total_unrealized_pnl_usd=round(summary.total_unrealized_pnl_usd, 2),
            total_pnl_usd=round(summary.total_pnl_usd, 2),
            total_trades=summary.total_trades,
            winning_trades=summary.winning_trades,
            losing_trades=summary.losing_trades,
            win_rate=round(summary.win_rate, 1),
            best_trade_pnl_pct=round(summary.best_trade_pnl_pct, 2),
            worst_trade_pnl_pct=round(summary.worst_trade_pnl_pct, 2),
            avg_trade_pnl_pct=round(summary.avg_trade_pnl_pct, 2),
            account_value=round(summary.account_value, 2),
            free_balance=round(summary.free_balance, 2),
            open_positions_count=summary.open_positions_count,
            active_strategies=summary.active_strategies,
            total_strategies=summary.total_strategies,
            strategy_stats=[
                StrategyStatsResponse(
                    strategy_id=s.strategy_id,
                    strategy_name=s.strategy_name,
                    asset=s.asset,
                    timeframe=s.timeframe,
                    status=s.status,
                    leverage=s.leverage,
                    total_trades=s.total_trades,
                    winning_trades=s.winning_trades,
                    losing_trades=s.losing_trades,
                    realized_pnl_usd=round(s.realized_pnl_usd, 2),
                    realized_pnl_pct=round(s.realized_pnl_pct, 2),
                    avg_pnl_pct=round(s.avg_pnl_pct, 2),
                    best_trade_pct=round(s.best_trade_pct, 2),
                    worst_trade_pct=round(s.worst_trade_pct, 2),
                    win_rate=round(s.win_rate, 1),
                )
                for s in summary.strategy_stats
            ],
        )


@router.get("/{user_id}/trades", response_model=TradesListResponse)
async def get_user_trades_endpoint(
    user_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    strategy_id: Optional[int] = Query(default=None),
    action: Optional[str] = Query(default=None, regex="^(open|close)$"),
):
    """Get paginated trade history for a user."""
    async with async_session_factory() as session:
        # Verify user exists
        result = await session.execute(
            select(User).where(User.id == user_id)
        )
        user = result.scalar_one_or_none()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        trades, total = await get_user_trades(
            session, user_id, limit, offset, strategy_id, action,
        )

        return TradesListResponse(
            trades=[
                TradeResponse(
                    id=t.id,
                    strategy_id=t.strategy_id,
                    strategy_name=(
                        t.strategy.name if t.strategy else None
                    ),
                    asset=t.asset,
                    side=t.side,
                    action=t.action,
                    size=t.size,
                    entry_price=t.entry_price,
                    exit_price=t.exit_price,
                    pnl_usd=round(t.pnl, 2) if t.pnl else None,
                    pnl_pct=round(t.pnl_pct, 2) if t.pnl_pct else None,
                    leverage=t.leverage or 1,
                    hl_status=t.hl_status,
                    created_at=t.created_at.isoformat() if t.created_at else "",
                )
                for t in trades
            ],
            total=total,
            limit=limit,
            offset=offset,
        )
