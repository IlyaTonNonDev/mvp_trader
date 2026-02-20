"""
Tests for the backtesting engine.
"""

import math
from unittest.mock import patch

import pandas as pd
import numpy as np
import pytest

from app.core.backtester import (
    run_backtest,
    format_backtest_result,
    BacktestResult,
    BacktestTrade,
)
from app.core.preset_strategies import (
    PRESET_STRATEGIES,
    get_preset_by_id,
    get_strategy_dict_for_engine,
)


# ── Fixtures ─────────────────────────────────────────────────────

def _make_candles(n: int = 500, start_price: float = 100.0) -> list[dict]:
    """Generate synthetic candle data with a trend + noise pattern."""
    candles = []
    price = start_price
    ts = 1700000000000  # base timestamp in ms

    for i in range(n):
        # Sine wave + slight uptrend + noise
        trend = 0.01 * i
        wave = 5 * math.sin(i / 30)
        noise = (hash(str(i)) % 100 - 50) / 100  # deterministic noise
        price_at = start_price + trend + wave + noise

        o = price_at
        h = price_at + abs(noise) + 0.5
        l = price_at - abs(noise) - 0.5
        c = price_at + noise * 0.3
        v = 1000 + (hash(str(i + 42)) % 500)

        candles.append({
            "t": ts + i * 3600000,  # 1h candles
            "T": ts + (i + 1) * 3600000,
            "s": "BTC",
            "i": "1h",
            "o": o,
            "h": h,
            "l": l,
            "c": c,
            "v": v,
            "n": 100,
        })
    return candles


SAMPLE_STRATEGY = {
    "name": "Test RSI Strategy",
    "asset": "BTC",
    "timeframe": "1h",
    "leverage": 1,
    "position_size_pct": 10.0,
    "entry_long": {
        "conditions": [
            {"indicator": "RSI", "params": {"period": 14}, "operator": "<", "value": 35}
        ],
        "logic": "AND",
    },
    "exit_long": {
        "conditions": [
            {"indicator": "RSI", "params": {"period": 14}, "operator": ">", "value": 65}
        ],
        "logic": "AND",
    },
    "risk": {
        "stop_loss_pct": 5.0,
        "take_profit_pct": 10.0,
        "max_open_positions": 1,
    },
}

STRATEGY_NO_ENTRIES = {
    "name": "Impossible Strategy",
    "asset": "BTC",
    "timeframe": "1h",
    "leverage": 1,
    "position_size_pct": 10.0,
    "entry_long": {
        "conditions": [
            {"indicator": "RSI", "params": {"period": 14}, "operator": "<", "value": 1}
        ],
        "logic": "AND",
    },
    "risk": {},
}


# ── Tests ────────────────────────────────────────────────────────


@patch("app.core.backtester.hl.get_candles")
def test_backtest_produces_result(mock_candles):
    """Backtest runs and returns a BacktestResult."""
    mock_candles.return_value = _make_candles(500)

    result = run_backtest(SAMPLE_STRATEGY, days=30)

    assert isinstance(result, BacktestResult)
    assert result.coin == "BTC"
    assert result.timeframe == "1h"
    assert result.candles_analyzed > 0
    assert result.error is None


@patch("app.core.backtester.hl.get_candles")
def test_backtest_metrics_valid(mock_candles):
    """Backtest metrics are within valid ranges."""
    mock_candles.return_value = _make_candles(500)

    result = run_backtest(SAMPLE_STRATEGY, days=30)

    assert 0 <= result.win_rate <= 100
    assert result.max_drawdown_pct >= 0
    assert result.total_trades == result.winning_trades + result.losing_trades


@patch("app.core.backtester.hl.get_candles")
def test_backtest_no_candles(mock_candles):
    """Return error when no candles available."""
    mock_candles.return_value = []

    result = run_backtest(SAMPLE_STRATEGY, days=30)

    assert result.error is not None
    assert result.total_trades == 0


@patch("app.core.backtester.hl.get_candles")
def test_backtest_no_entries(mock_candles):
    """Strategy with impossible conditions produces 0 trades."""
    mock_candles.return_value = _make_candles(500)

    result = run_backtest(STRATEGY_NO_ENTRIES, days=30)

    assert result.error is None
    assert result.total_trades == 0


@patch("app.core.backtester.hl.get_candles")
def test_backtest_preset_strategy(mock_candles):
    """Preset strategies are valid and run in backtester."""
    mock_candles.return_value = _make_candles(500)

    preset = get_preset_by_id("rsi")
    assert preset is not None
    strategy = get_strategy_dict_for_engine(preset)

    result = run_backtest(strategy, days=30)

    assert isinstance(result, BacktestResult)
    assert result.error is None
    assert result.strategy_name == preset["name"]


@patch("app.core.backtester.hl.get_candles")
def test_backtest_short_strategy(mock_candles):
    """Test short strategy also works."""
    mock_candles.return_value = _make_candles(500)

    short_strategy = {
        "name": "Short RSI",
        "asset": "ETH",
        "timeframe": "1h",
        "leverage": 2,
        "position_size_pct": 20.0,
        "entry_short": {
            "conditions": [
                {"indicator": "RSI", "params": {"period": 14}, "operator": ">", "value": 65}
            ],
            "logic": "AND",
        },
        "exit_short": {
            "conditions": [
                {"indicator": "RSI", "params": {"period": 14}, "operator": "<", "value": 35}
            ],
            "logic": "AND",
        },
        "risk": {
            "stop_loss_pct": 3.0,
            "take_profit_pct": 8.0,
        },
    }

    result = run_backtest(short_strategy, coin="ETH", days=30)

    assert result.coin == "ETH"
    assert result.error is None


def test_format_backtest_result_empty():
    """Format a result with 0 trades."""
    r = BacktestResult(
        coin="BTC",
        timeframe="1h",
        period_days=90,
        strategy_name="Test",
        candles_analyzed=2000,
    )
    text = format_backtest_result(r)
    assert "Нет сделок" in text


def test_format_backtest_result_error():
    """Format an error result."""
    r = BacktestResult(
        coin="BTC",
        timeframe="1h",
        period_days=90,
        strategy_name="Test",
        error="Something went wrong",
    )
    text = format_backtest_result(r)
    assert "Ошибка" in text


def test_format_backtest_result_with_trades():
    """Format a result with trades."""
    trades = [
        BacktestTrade(
            side="long",
            entry_price=100,
            exit_price=110,
            entry_time="2024-01-01",
            exit_time="2024-01-05",
            pnl_pct=10.0,
            pnl_usd=100.0,
            bars_held=96,
        ),
        BacktestTrade(
            side="long",
            entry_price=110,
            exit_price=105,
            entry_time="2024-01-10",
            exit_time="2024-01-12",
            pnl_pct=-4.5,
            pnl_usd=-45.0,
            bars_held=48,
        ),
    ]
    r = BacktestResult(
        coin="BTC",
        timeframe="1h",
        period_days=90,
        strategy_name="Test RSI",
        trades=trades,
        total_trades=2,
        winning_trades=1,
        losing_trades=1,
        total_pnl_pct=5.5,
        win_rate=50.0,
        avg_win_pct=10.0,
        avg_loss_pct=-4.5,
        max_drawdown_pct=4.5,
        sharpe_ratio=1.2,
        profit_factor=2.22,
        candles_analyzed=2160,
    )
    text = format_backtest_result(r)
    assert "P&amp;L" in text or "P&L" in text
    assert "50.0%" in text
    assert "Последние сделки" in text
