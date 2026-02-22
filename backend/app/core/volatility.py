"""
Volatility ranking by timeframe.

Uses ATR(14) as % of price (ATR%) over the last 7 days to rank assets.
"""

from __future__ import annotations

from typing import Any

import pandas as pd
import pandas_ta_classic as ta
import structlog

from app.core import hyperliquid as hl
from app.core.indicators import candles_to_dataframe

logger = structlog.get_logger()

# Активы для рейтинга волатильности (торгуемые на HL)
VOLATILITY_ASSETS = [
    "BTC", "ETH", "SOL", "HYPE", "TON", "DOGE", "PEPE", "WIF",
    "AVAX", "ARB", "OP", "SUI", "XRP", "LINK", "NEAR", "APT",
]

DEFAULT_TIMEFRAMES = ["15m", "1h", "4h"]
LOOKBACK_HOURS = 168  # 7 days
ATR_PERIOD = 14
TOP_N = 8


def _volatility_pct_for_candles(candles: list[dict[str, Any]]) -> float | None:
    """Compute ATR(14)% = (ATR/close)*100 from candles. Returns None if not enough data."""
    if not candles or len(candles) < ATR_PERIOD + 1:
        return None
    df = candles_to_dataframe(candles)
    df[f"ATR_{ATR_PERIOD}"] = ta.atr(df["high"], df["low"], df["close"], length=ATR_PERIOD)
    last = df.iloc[-1]
    atr = last.get(f"ATR_{ATR_PERIOD}")
    close = last.get("close")
    if pd.isna(atr) or pd.isna(close) or close <= 0:
        return None
    return float((atr / close) * 100)


def volatility_for_asset_timeframe(coin: str, timeframe: str) -> tuple[str, float] | None:
    """
    Get ATR% for one asset and timeframe. Returns (coin, atr_pct) or None on error.
    """
    try:
        candles = hl.get_candles(coin, timeframe, LOOKBACK_HOURS)
        pct = _volatility_pct_for_candles(candles)
        if pct is not None:
            return (coin, round(pct, 2))
    except Exception as e:
        logger.debug("Volatility fetch failed", coin=coin, timeframe=timeframe, error=str(e))
    return None


def get_top_volatile_assets(
    timeframes: list[str] | None = None,
    assets: list[str] | None = None,
    top_n: int = TOP_N,
) -> dict[str, list[tuple[str, float]]]:
    """
    Rank assets by ATR% per timeframe.

    Returns:
        { "1h": [(ETH, 2.5), (BTC, 2.1), ...], "4h": [...], ... }
    """
    timeframes = timeframes or DEFAULT_TIMEFRAMES
    assets = assets or VOLATILITY_ASSETS
    result: dict[str, list[tuple[str, float]]] = {tf: [] for tf in timeframes}

    for tf in timeframes:
        rows: list[tuple[str, float]] = []
        for coin in assets:
            pair = volatility_for_asset_timeframe(coin, tf)
            if pair:
                rows.append(pair)
        rows.sort(key=lambda x: x[1], reverse=True)
        result[tf] = rows[:top_n]
    return result


def format_volatility_message(data: dict[str, list[tuple[str, float]]]) -> str:
    """Format volatility ranking for Telegram (HTML)."""
    lines = ["📊 <b>Самые волатильные активы</b> (ATR% за 7 дней)\n"]
    for tf in data:
        items = data[tf]
        if not items:
            lines.append(f"<b>{tf}</b>: —")
            continue
        parts = [f"{coin} {pct}%" for coin, pct in items]
        lines.append(f"<b>{tf}</b>: " + ", ".join(parts))
    return "\n".join(lines)
