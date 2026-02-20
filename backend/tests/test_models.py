"""Tests for SQLAlchemy models — basic instantiation and repr."""

from app.models.user import User
from app.models.wallet import Wallet
from app.models.strategy import Strategy
from app.models.trade import Trade
from app.models.prompt_usage import PromptUsage


def test_user_repr():
    """User repr should not expose sensitive data."""
    user = User(
        id=1,
        telegram_id=123456789,
        username="test_user",
        wallet_type="generated",
    )
    r = repr(user)
    assert "123456789" in r
    assert "test_user" in r
    assert "generated" in r


def test_wallet_repr_hides_key():
    """Wallet repr must NEVER expose encrypted_key."""
    wallet = Wallet(
        id=1,
        user_id=1,
        wallet_type="generated",
        address="0xA3f1234567890abcdef1234567890abcdef82C1",
        encrypted_key="gAAAAABf_super_secret_encrypted_key_data_here",
    )
    r = repr(wallet)
    assert "super_secret" not in r
    assert "encrypted" not in r.lower() or "encrypted_key" not in r
    # Should show truncated address
    assert "0xA3f1" in r
    assert "82C1" in r


def test_strategy_repr():
    """Strategy repr should show basic info."""
    strategy = Strategy(
        id=1,
        user_id=1,
        name="BTC RSI Reversal",
        asset="BTC",
        timeframe="1h",
        rules={"entry_long": {}},
        status="draft",
    )
    r = repr(strategy)
    assert "BTC RSI Reversal" in r
    assert "BTC" in r
    assert "draft" in r


def test_trade_repr():
    """Trade repr should show basic trade info."""
    trade = Trade(
        id=1,
        user_id=1,
        asset="ETH",
        side="long",
        action="open",
        size=1.5,
    )
    r = repr(trade)
    assert "long" in r
    assert "open" in r
    assert "ETH" in r


def test_prompt_usage_repr():
    """PromptUsage repr should show usage info."""
    pu = PromptUsage(
        id=1,
        user_id=1,
        is_free=True,
        stars_amount=0,
        prompt_text="Buy BTC when RSI < 30",
    )
    r = repr(pu)
    assert "user_id=1" in r
    assert "free=True" in r
