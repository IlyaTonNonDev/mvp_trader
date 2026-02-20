"""
Marketplace API endpoints.

GET  /api/marketplace — list published strategies with stats
GET  /api/marketplace/{pricing_id} — single strategy details
GET  /api/creators/{creator_id}/earnings — creator earnings breakdown
"""

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.db.session import async_session_factory
from app.models.user import User
from app.models.strategy import Strategy
from app.models.subscription import StrategyPricing
from app.core.marketplace_service import get_marketplace_listings, get_creator_earnings, _auto_title

from sqlalchemy import select
from sqlalchemy.orm import selectinload

router = APIRouter(tags=["marketplace"])


# ── Response schemas ──────────────────────────────────────────────


class MarketplaceItem(BaseModel):
    pricing_id: int
    name: str
    description: str
    asset: str
    creator_name: str
    creator_id: int
    price_tier: str
    price_stars: int
    subscriber_count: int
    total_pnl_pct: float
    sharpe_ratio: float
    total_trades: int
    win_rate: float


class MarketplaceResponse(BaseModel):
    items: list[MarketplaceItem]
    total: int
    limit: int
    offset: int


class EarningsStrategyBreakdown(BaseModel):
    strategy_id: int
    payments: int
    earned_stars: int


class CreatorEarningsResponse(BaseModel):
    creator_id: int
    total_payments: int
    total_stars_received: int
    creator_stars_earned: int
    per_strategy: list[EarningsStrategyBreakdown]


# ── Endpoints ─────────────────────────────────────────────────────


@router.get("/api/marketplace", response_model=MarketplaceResponse)
async def list_marketplace(
    sort_by: str = Query(
        default="subscribers",
        regex="^(subscribers|pnl|sharpe|newest|price_low|price_high)$",
    ),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    """List marketplace strategies with stats and sorting."""
    async with async_session_factory() as session:
        listings, total = await get_marketplace_listings(
            session, sort_by=sort_by, limit=limit, offset=offset,
        )

        return MarketplaceResponse(
            items=[
                MarketplaceItem(
                    pricing_id=item["pricing_id"],
                    name=item["name"],
                    description=item["description"],
                    asset=item["asset"],
                    creator_name=item["creator_name"],
                    creator_id=item["creator_id"],
                    price_tier=item["price_tier"],
                    price_stars=item["price_stars"],
                    subscriber_count=item["subscriber_count"],
                    total_pnl_pct=round(item["total_pnl_pct"], 2),
                    sharpe_ratio=round(item["sharpe_ratio"], 2),
                    total_trades=item["total_trades"],
                    win_rate=round(item["win_rate"], 1),
                )
                for item in listings
            ],
            total=total,
            limit=limit,
            offset=offset,
        )


@router.get("/api/marketplace/{pricing_id}", response_model=MarketplaceItem)
async def get_marketplace_item(pricing_id: int):
    """Get a single marketplace listing."""
    async with async_session_factory() as session:
        result = await session.execute(
            select(StrategyPricing)
            .options(
                selectinload(StrategyPricing.strategy).selectinload(Strategy.user),
            )
            .where(StrategyPricing.id == pricing_id)
        )
        pricing = result.scalar_one_or_none()

        if not pricing or not pricing.strategy:
            raise HTTPException(status_code=404, detail="Strategy not found")

        strat = pricing.strategy
        creator = strat.user
        creator_name = creator.public_name if creator else "Unknown"

        public_name = pricing.public_title or _auto_title(strat)

        return MarketplaceItem(
            pricing_id=pricing.id,
            name=public_name,
            description=pricing.description or "",
            asset=strat.asset,
            creator_name=creator_name,
            creator_id=strat.user_id,
            price_tier=pricing.price_tier,
            price_stars=pricing.price_stars,
            subscriber_count=pricing.subscriber_count,
            total_pnl_pct=round(pricing.total_pnl_pct, 2),
            sharpe_ratio=round(pricing.sharpe_ratio, 2),
            total_trades=pricing.total_trades,
            win_rate=round(pricing.win_rate, 1),
        )


@router.get("/api/creators/{creator_id}/earnings", response_model=CreatorEarningsResponse)
async def get_earnings(creator_id: int):
    """Get creator earnings breakdown."""
    async with async_session_factory() as session:
        # Verify creator exists
        result = await session.execute(
            select(User).where(User.id == creator_id)
        )
        if not result.scalar_one_or_none():
            raise HTTPException(status_code=404, detail="Creator not found")

        data = await get_creator_earnings(session, creator_id)

        return CreatorEarningsResponse(
            creator_id=data["creator_id"],
            total_payments=data["total_payments"],
            total_stars_received=data["total_stars_received"],
            creator_stars_earned=data["creator_stars_earned"],
            per_strategy=[
                EarningsStrategyBreakdown(
                    strategy_id=ps["strategy_id"],
                    payments=ps["payments"],
                    earned_stars=ps["earned_stars"],
                )
                for ps in data["per_strategy"]
            ],
        )
