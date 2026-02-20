"""Tests for Hyperliquid wrapper — market data functions."""

import pytest
from unittest.mock import patch, MagicMock


def test_get_price_returns_float():
    """get_price should return a float for known coins."""
    mock_info = MagicMock()
    mock_info.all_mids.return_value = {"BTC": "97000.5", "ETH": "3200.1"}

    with patch("app.core.hyperliquid._get_info", return_value=mock_info):
        from app.core.hyperliquid import get_price
        price = get_price("BTC")
        assert price == 97000.5

        price_eth = get_price("ETH")
        assert price_eth == 3200.1


def test_get_price_unknown_coin():
    """get_price should return None for unknown coins."""
    mock_info = MagicMock()
    mock_info.all_mids.return_value = {"BTC": "97000.5"}

    with patch("app.core.hyperliquid._get_info", return_value=mock_info):
        from app.core.hyperliquid import get_price
        assert get_price("NONEXISTENT") is None


def test_get_price_case_insensitive():
    """get_price should be case-insensitive."""
    mock_info = MagicMock()
    mock_info.all_mids.return_value = {"BTC": "97000.5"}

    with patch("app.core.hyperliquid._get_info", return_value=mock_info):
        from app.core.hyperliquid import get_price
        assert get_price("btc") == 97000.5
        assert get_price("Btc") == 97000.5


def test_get_all_prices():
    """get_all_prices should return dict."""
    mock_info = MagicMock()
    mock_info.all_mids.return_value = {"BTC": "97000", "ETH": "3200"}

    with patch("app.core.hyperliquid._get_info", return_value=mock_info):
        from app.core.hyperliquid import get_all_prices
        prices = get_all_prices()
        assert isinstance(prices, dict)
        assert "BTC" in prices


def test_get_balance_empty():
    """get_balance should return zeros when user_state fails."""
    with patch("app.core.hyperliquid.get_user_state", return_value=None):
        from app.core.hyperliquid import get_balance
        b = get_balance("0x0000000000000000000000000000000000000000")
        assert b["account_value"] == 0.0
        assert b["free_balance"] == 0.0


def test_get_balance_with_data():
    """get_balance should parse marginSummary correctly."""
    state = {
        "marginSummary": {
            "accountValue": "5000.50",
            "totalMarginUsed": "2000.00",
        },
        "assetPositions": [],
    }
    with patch("app.core.hyperliquid.get_user_state", return_value=state):
        from app.core.hyperliquid import get_balance
        b = get_balance("0xABC")
        assert b["account_value"] == 5000.50
        assert b["total_margin_used"] == 2000.00
        assert b["free_balance"] == 3000.50


def test_get_open_positions_empty():
    """No positions when state is None."""
    with patch("app.core.hyperliquid.get_user_state", return_value=None):
        from app.core.hyperliquid import get_open_positions
        assert get_open_positions("0xABC") == []


def test_get_open_positions_with_data():
    """Should parse positions from user_state."""
    state = {
        "marginSummary": {},
        "assetPositions": [
            {
                "position": {
                    "coin": "BTC",
                    "szi": "0.05",
                    "entryPx": "95000",
                    "unrealizedPnl": "100.5",
                    "leverage": {"value": "5"},
                    "liquidationPx": "80000",
                }
            },
            {
                "position": {
                    "coin": "ETH",
                    "szi": "0",  # Closed position — should be filtered
                    "entryPx": "3000",
                    "unrealizedPnl": "0",
                    "leverage": {"value": "1"},
                }
            },
        ],
    }
    with patch("app.core.hyperliquid.get_user_state", return_value=state):
        from app.core.hyperliquid import get_open_positions
        positions = get_open_positions("0xABC")
        assert len(positions) == 1
        assert positions[0]["coin"] == "BTC"
        assert positions[0]["size"] == 0.05
        assert positions[0]["entry_price"] == 95000.0
        assert positions[0]["unrealized_pnl"] == 100.5


def test_builder_params_empty():
    """Builder params should be None when HL_BUILDER_ADDRESS is not set."""
    with patch("app.core.hyperliquid.settings") as mock_settings:
        mock_settings.HL_BUILDER_ADDRESS = ""
        from app.core.hyperliquid import _get_builder_params
        assert _get_builder_params() is None


def test_builder_params_set():
    """Builder params should include address and fee."""
    with patch("app.core.hyperliquid.settings") as mock_settings:
        mock_settings.HL_BUILDER_ADDRESS = "0xBUILDER"
        from app.core.hyperliquid import _get_builder_params
        params = _get_builder_params()
        assert params["b"] == "0xBUILDER"
        assert params["f"] == 10  # 1bp
