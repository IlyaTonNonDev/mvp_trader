"""Tests for technical indicators engine."""

import pandas as pd
import numpy as np
from app.core.indicators import (
    candles_to_dataframe,
    compute_indicators,
    get_latest_indicators,
    evaluate_condition,
    evaluate_rule,
)


def _make_candles(n: int = 100) -> list[dict]:
    """Generate synthetic candle data for testing."""
    import time
    base_time = int(time.time() * 1000) - n * 3600 * 1000
    candles = []
    price = 50000.0
    for i in range(n):
        # Simple random walk
        change = (hash(f"seed_{i}") % 1000 - 500) / 10  # -50 to +50
        o = price
        h = price + abs(change) + 10
        l = price - abs(change) - 10
        c = price + change
        v = 100 + (i % 50)
        price = c
        candles.append({
            "t": base_time + i * 3600 * 1000,
            "o": str(o),
            "h": str(h),
            "l": str(l),
            "c": str(c),
            "v": str(v),
        })
    return candles


def test_candles_to_dataframe_empty():
    """Empty candles should return empty DataFrame."""
    df = candles_to_dataframe([])
    assert df.empty


def test_candles_to_dataframe_structure():
    """Should produce DataFrame with OHLCV columns."""
    candles = _make_candles(50)
    df = candles_to_dataframe(candles)

    assert not df.empty
    assert len(df) == 50
    assert "open" in df.columns
    assert "high" in df.columns
    assert "low" in df.columns
    assert "close" in df.columns
    assert "volume" in df.columns
    assert df["close"].dtype == float


def test_compute_indicators_adds_rsi():
    """RSI column should be added after compute."""
    candles = _make_candles(100)
    df = candles_to_dataframe(candles)
    df = compute_indicators(df)

    assert "RSI_14" in df.columns
    # RSI should be between 0 and 100
    rsi_vals = df["RSI_14"].dropna()
    assert len(rsi_vals) > 0
    assert (rsi_vals >= 0).all()
    assert (rsi_vals <= 100).all()


def test_compute_indicators_adds_ema():
    """EMA columns should be present."""
    candles = _make_candles(100)
    df = candles_to_dataframe(candles)
    df = compute_indicators(df)

    assert "EMA_21" in df.columns
    assert "EMA_55" in df.columns


def test_compute_indicators_adds_atr():
    """ATR column should be present."""
    candles = _make_candles(100)
    df = candles_to_dataframe(candles)
    df = compute_indicators(df)

    assert "ATR_14" in df.columns
    atr_vals = df["ATR_14"].dropna()
    assert (atr_vals >= 0).all()


def test_compute_indicators_adds_macd():
    """MACD columns should be present."""
    candles = _make_candles(100)
    df = candles_to_dataframe(candles)
    df = compute_indicators(df)

    macd_cols = [c for c in df.columns if "MACD" in c]
    assert len(macd_cols) >= 2  # At least MACD line + histogram


def test_compute_indicators_adds_bollinger():
    """Bollinger Bands columns should be present."""
    candles = _make_candles(100)
    df = candles_to_dataframe(candles)
    df = compute_indicators(df)

    bb_cols = [c for c in df.columns if "BB" in c]
    assert len(bb_cols) >= 2  # At least upper + lower


def test_compute_indicators_adds_volume_sma():
    """Volume SMA should be present."""
    candles = _make_candles(100)
    df = candles_to_dataframe(candles)
    df = compute_indicators(df)

    assert "Volume_SMA_20" in df.columns


def test_get_latest_indicators():
    """Should return dict with latest values, no NaN."""
    candles = _make_candles(100)
    df = candles_to_dataframe(candles)
    df = compute_indicators(df)
    latest = get_latest_indicators(df)

    assert isinstance(latest, dict)
    assert "RSI_14" in latest
    # No NaN in values (should be None instead)
    for k, v in latest.items():
        if v is not None:
            assert not (isinstance(v, float) and np.isnan(v)), f"{k} is NaN"


def test_evaluate_condition_rsi():
    """Should evaluate RSI < 30 condition."""
    candles = _make_candles(100)
    df = candles_to_dataframe(candles)
    df = compute_indicators(df)

    last_rsi = df["RSI_14"].iloc[-1]

    condition_true = {
        "indicator": "RSI",
        "params": {"period": 14},
        "operator": "<",
        "value": last_rsi + 10,  # Will be true
    }
    assert evaluate_condition(df, condition_true) is True

    condition_false = {
        "indicator": "RSI",
        "params": {"period": 14},
        "operator": "<",
        "value": last_rsi - 10,  # Will be false
    }
    assert evaluate_condition(df, condition_false) is False


def test_evaluate_condition_cross_indicator():
    """Should evaluate EMA_21 > EMA_55 cross-comparison."""
    candles = _make_candles(100)
    df = candles_to_dataframe(candles)
    df = compute_indicators(df)

    ema21 = df["EMA_21"].iloc[-1]
    ema55 = df["EMA_55"].iloc[-1]

    condition = {
        "indicator": "EMA",
        "params": {"period": 21},
        "compare_to": "EMA",
        "compare_params": {"period": 55},
        "operator": ">" if ema21 > ema55 else "<",
    }
    assert evaluate_condition(df, condition) is True


def test_evaluate_rule_and():
    """AND logic: all conditions must be true."""
    candles = _make_candles(100)
    df = candles_to_dataframe(candles)
    df = compute_indicators(df)

    last_rsi = df["RSI_14"].iloc[-1]

    rule = {
        "conditions": [
            {"indicator": "RSI", "params": {"period": 14}, "operator": "<", "value": last_rsi + 10},
            {"indicator": "RSI", "params": {"period": 14}, "operator": ">", "value": last_rsi - 10},
        ],
        "logic": "AND",
    }
    assert evaluate_rule(df, rule) is True


def test_evaluate_rule_or():
    """OR logic: at least one condition must be true."""
    candles = _make_candles(100)
    df = candles_to_dataframe(candles)
    df = compute_indicators(df)

    last_rsi = df["RSI_14"].iloc[-1]

    rule = {
        "conditions": [
            {"indicator": "RSI", "params": {"period": 14}, "operator": "<", "value": 0},  # Always false
            {"indicator": "RSI", "params": {"period": 14}, "operator": ">", "value": last_rsi - 10},  # True
        ],
        "logic": "OR",
    }
    assert evaluate_rule(df, rule) is True


def test_evaluate_rule_none():
    """None rule should return False."""
    candles = _make_candles(100)
    df = candles_to_dataframe(candles)
    assert evaluate_rule(df, None) is False
    assert evaluate_rule(df, {}) is False
