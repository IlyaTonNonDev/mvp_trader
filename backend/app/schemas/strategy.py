"""
Pydantic schemas for strategy parsing and validation.

These schemas define the JSON format that the LLM must produce
when parsing a user's natural language trading strategy.
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class ConditionSchema(BaseModel):
    """Single trading condition."""
    indicator: str = Field(..., description="Indicator name: RSI, EMA, SMA, MACD, Bollinger, ATR, StochRSI, Supertrend, price, volume")
    params: dict = Field(default_factory=dict, description="Indicator params, e.g. {'period': 14}")
    operator: str = Field(..., description="Comparison: <, >, <=, >=, ==, crosses_above, crosses_below")
    value: Optional[float] = Field(default=None, description="Threshold value (for absolute comparisons)")
    compare_to: Optional[str] = Field(default=None, description="Second indicator for cross-comparison")
    compare_params: Optional[dict] = Field(default=None, description="Params for the second indicator")


class RuleSchema(BaseModel):
    """Set of conditions with AND/OR logic."""
    conditions: list[ConditionSchema] = Field(..., min_length=1)
    logic: str = Field(default="AND", description="'AND' or 'OR'")


class RiskSchema(BaseModel):
    """Risk management parameters."""
    stop_loss_pct: Optional[float] = Field(default=None, ge=0, le=100, description="Stop-loss in %")
    take_profit_pct: Optional[float] = Field(default=None, ge=0, le=1000, description="Take-profit in %")
    max_open_positions: int = Field(default=1, ge=1, le=10)
    trailing_stop_pct: Optional[float] = Field(default=None, ge=0, le=100)


class ParsedStrategySchema(BaseModel):
    """
    Complete parsed strategy — the output format from LLM.

    This is what Claude must return after parsing the user's prompt.
    """
    name: str = Field(..., max_length=255, description="Short strategy name")
    description: str = Field(default="", description="Brief description")
    asset: str = Field(..., description="Trading pair: BTC, ETH, SOL, etc.")
    timeframe: str = Field(..., description="Candle timeframe: 5m, 15m, 30m, 1h, 4h, 1d")
    leverage: int = Field(default=1, ge=1, le=100)
    position_size_pct: float = Field(default=10.0, ge=1, le=100, description="% of free balance per trade")

    entry_long: Optional[RuleSchema] = Field(default=None, description="Conditions to open long")
    exit_long: Optional[RuleSchema] = Field(default=None, description="Conditions to close long")
    entry_short: Optional[RuleSchema] = Field(default=None, description="Conditions to open short")
    exit_short: Optional[RuleSchema] = Field(default=None, description="Conditions to close short")

    risk: RiskSchema = Field(default_factory=RiskSchema)


class StrategyParseRequest(BaseModel):
    """Request to parse a natural language prompt into a strategy."""
    prompt: str = Field(..., min_length=10, max_length=2000, description="User's strategy description")


class StrategyParseResponse(BaseModel):
    """Response from strategy parsing."""
    success: bool
    strategy: Optional[ParsedStrategySchema] = None
    questions: Optional[list[str]] = None
    error: Optional[str] = None
