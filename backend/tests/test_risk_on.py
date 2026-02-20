"""
Tests for Risk-on service (exceptional day detection, side).
"""

from unittest.mock import patch

import pytest

from app.config import RISK_ON_DAILY_RETURN_THRESHOLD_PCT
from app.core.risk_on_service import is_exceptional_day, get_risk_on_side


def _candles_last_day(open_px: float, close_px: float) -> list[dict]:
    """One previous day candle; return is (close-open)/open * 100."""
    return [
        {"t": 0, "o": str(open_px), "h": max(open_px, close_px), "l": min(open_px, close_px), "c": str(close_px), "v": 1},
        {"t": 86400000, "o": str(close_px), "h": close_px, "l": close_px, "c": str(close_px), "v": 1},
    ]


@patch("app.core.risk_on_service.hl.get_candles")
def test_is_exceptional_day_yes_positive(mock_get_candles):
    # +6% day => exceptional
    mock_get_candles.return_value = _candles_last_day(100.0, 106.0)
    assert is_exceptional_day("BTC") is True


@patch("app.core.risk_on_service.hl.get_candles")
def test_is_exceptional_day_yes_negative(mock_get_candles):
    # -5% day => exceptional (threshold 5)
    mock_get_candles.return_value = _candles_last_day(100.0, 95.0)
    assert is_exceptional_day("BTC") is True


@patch("app.core.risk_on_service.hl.get_candles")
def test_is_exceptional_day_no(mock_get_candles):
    # +2% day => not exceptional
    mock_get_candles.return_value = _candles_last_day(100.0, 102.0)
    assert is_exceptional_day("BTC") is False


@patch("app.core.risk_on_service.hl.get_candles")
def test_get_risk_on_side_long(mock_get_candles):
    mock_get_candles.return_value = _candles_last_day(100.0, 106.0)
    assert get_risk_on_side("BTC") == "long"


@patch("app.core.risk_on_service.hl.get_candles")
def test_get_risk_on_side_short(mock_get_candles):
    mock_get_candles.return_value = _candles_last_day(100.0, 94.0)
    assert get_risk_on_side("BTC") == "short"


@patch("app.core.risk_on_service.hl.get_candles")
def test_get_risk_on_side_none(mock_get_candles):
    mock_get_candles.return_value = _candles_last_day(100.0, 102.0)
    assert get_risk_on_side("BTC") is None
