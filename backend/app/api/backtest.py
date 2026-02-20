"""
Backtest API endpoints.

POST /api/backtest — run a backtest on a parsed strategy.
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field
from fastapi import APIRouter, HTTPException

from app.core.backtester import run_backtest, BacktestResult

router = APIRouter(prefix="/api/backtest", tags=["backtest"])


class BacktestRequest(BaseModel):
    """Request to run a backtest."""
    strategy: dict = Field(..., description="Parsed strategy dict (from LLM)")
    days: int = Field(default=90, ge=7, le=365, description="Backtest period in days")


class BacktestResponse(BaseModel):
    """Backtest results."""
    coin: str
    timeframe: str
    period_days: int
    strategy_name: str
    total_trades: int
    winning_trades: int
    losing_trades: int
    total_pnl_pct: float
    annual_return_pct: float
    win_rate: float
    avg_win_pct: float
    avg_loss_pct: float
    max_drawdown_pct: float
    sharpe_ratio: float
    profit_factor: float
    candles_analyzed: int
    error: Optional[str] = None


@router.post("", response_model=BacktestResponse)
async def backtest_strategy(request: BacktestRequest):
    """Run a backtest of a parsed strategy on historical data."""
    try:
        result = run_backtest(
            strategy=request.strategy,
            days=request.days,
        )
        return BacktestResponse(
            coin=result.coin,
            timeframe=result.timeframe,
            period_days=result.period_days,
            strategy_name=result.strategy_name,
            total_trades=result.total_trades,
            winning_trades=result.winning_trades,
            losing_trades=result.losing_trades,
            total_pnl_pct=result.total_pnl_pct,
            annual_return_pct=result.annual_return_pct,
            win_rate=result.win_rate,
            avg_win_pct=result.avg_win_pct,
            avg_loss_pct=result.avg_loss_pct,
            max_drawdown_pct=result.max_drawdown_pct,
            sharpe_ratio=result.sharpe_ratio,
            profit_factor=result.profit_factor,
            candles_analyzed=result.candles_analyzed,
            error=result.error,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Backtest error: {str(e)[:300]}")
