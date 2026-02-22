"""
Risk-on strategy — runs only on exceptional days (strong daily move).

Trend-following: long on strong up day, short on strong down day.
Leverage 25x–50x, configurable position size. One open per user per day.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import (
    RISK_ON_COIN,
    RISK_ON_DAILY_RETURN_THRESHOLD_PCT,
    RISK_ON_LEVERAGE_MIN,
    RISK_ON_POSITION_SIZE_PCT_DEFAULT,
)
from app.core import hyperliquid as hl
from app.core.wallet_manager import decrypt_private_key
from app.models.user import User
from app.models.wallet import Wallet
from app.models.trade import Trade
from app.models.risk_on_log import RiskOnLog

logger = structlog.get_logger()


def is_exceptional_day(coin: str) -> bool:
    """
    True if the last closed daily candle has |return| >= threshold.
    """
    try:
        candles = hl.get_candles(coin, "1d", 48)
        if not candles or len(candles) < 2:
            return False
        # Last closed day: often the previous candle (current day may be incomplete)
        c = candles[-2]
        o, cl = float(c["o"]), float(c["c"])
        if o <= 0:
            return False
        ret_pct = (cl - o) / o * 100
        return abs(ret_pct) >= RISK_ON_DAILY_RETURN_THRESHOLD_PCT
    except Exception as e:
        logger.warning("Risk-on is_exceptional_day failed", coin=coin, error=str(e))
        return False


def get_risk_on_side(coin: str) -> str | None:
    """
    "long" if last closed day strong up, "short" if strong down, else None.
    """
    try:
        candles = hl.get_candles(coin, "1d", 48)
        if not candles or len(candles) < 2:
            return None
        c = candles[-2]
        o, cl = float(c["o"]), float(c["c"])
        if o <= 0:
            return None
        ret_pct = (cl - o) / o * 100
        if ret_pct >= RISK_ON_DAILY_RETURN_THRESHOLD_PCT:
            return "long"
        if ret_pct <= -RISK_ON_DAILY_RETURN_THRESHOLD_PCT:
            return "short"
        return None
    except Exception as e:
        logger.warning("Risk-on get_risk_on_side failed", coin=coin, error=str(e))
        return None


async def already_risk_on_today(session: AsyncSession, user_id: int) -> bool:
    """True if we already opened Risk-on for this user today (UTC)."""
    today = datetime.now(timezone.utc).date()
    result = await session.execute(
        select(RiskOnLog.id).where(
            RiskOnLog.user_id == user_id,
            RiskOnLog.traded_at >= datetime(today.year, today.month, today.day, tzinfo=timezone.utc),
        ).limit(1)
    )
    return result.scalar_one_or_none() is not None


async def run_risk_on_for_user(
    session: AsyncSession,
    user: User,
    wallet: Wallet,
    bot: Any = None,
) -> dict[str, Any]:
    """
    If Risk-on is enabled and today is exceptional and we haven't opened yet,
    open one position (long/short) and log it.

    Returns:
        {"opened": True/False, "side": "long"|"short", "error": ...}
    """
    out: dict[str, Any] = {"opened": False, "side": None, "error": None}
    if not getattr(user, "risk_on_enabled", False):
        return out

    coin = RISK_ON_COIN
    if not is_exceptional_day(coin):
        return out

    side = get_risk_on_side(coin)
    if not side:
        return out

    if await already_risk_on_today(session, user.id):
        return out

    address = wallet.address
    open_positions = hl.get_open_positions(address)
    if any(p["coin"] == coin.upper() for p in open_positions):
        logger.info("Risk-on skip: user already has position", user_id=user.id, coin=coin)
        return out

    position_pct = getattr(user, "risk_on_position_size_pct", None) or RISK_ON_POSITION_SIZE_PCT_DEFAULT
    leverage = RISK_ON_LEVERAGE_MIN

    balance_info = hl.get_balance(address)
    free_balance = balance_info.get("free_balance", 0.0)
    if free_balance < 10:
        out["error"] = "low_balance"
        return out

    # min $10 or position_pct% of balance (whichever is larger)
    pct_size = free_balance * (position_pct / 100)
    size_usd = min(free_balance, max(10.0, pct_size))

    price = hl.get_price(coin)
    if not price or price <= 0:
        out["error"] = "no_price"
        return out

    size_asset = (size_usd * leverage) / price
    sz_decimals = hl.get_sz_decimals(coin)
    size_asset = round(size_asset, sz_decimals)
    if size_asset <= 0:
        out["error"] = "size_zero"
        return out

    try:
        private_key = decrypt_private_key(wallet.encrypted_key)
        account_address = address if wallet.wallet_type == "api_key" else None
    except Exception as e:
        out["error"] = f"key:{str(e)[:50]}"
        return out

    try:
        exchange = hl._get_exchange_from_key(private_key, account_address)
        exchange.update_leverage(leverage, coin.upper())
    except Exception as e:
        logger.warning("Risk-on set leverage failed", error=str(e))

    try:
        order_result = hl.place_market_order(
            private_key=private_key,
            coin=coin,
            is_buy=(side == "long"),
            size=size_asset,
            account_address=account_address,
        )
    except Exception as e:
        out["error"] = str(e)[:100]
        logger.error("Risk-on place order failed", user_id=user.id, error=str(e))
        return out

    filled, order_error = hl.parse_order_result(order_result)
    if not filled:
        out["error"] = order_error or "Order not filled"
        logger.warning(
            "Risk-on order rejected",
            user_id=user.id, coin=coin,
            error=order_error,
        )
        trade = Trade(
            user_id=user.id,
            strategy_id=None,
            asset=coin,
            side=side,
            action="open",
            size=size_asset,
            entry_price=0,
            exit_price=None,
            pnl=None,
            pnl_pct=None,
            leverage=leverage,
            hl_status=order_result.get("status", "rejected"),
            error_message=(order_error or "")[:500],
        )
        session.add(trade)
        await session.commit()
        return out

    trade = Trade(
        user_id=user.id,
        strategy_id=None,
        asset=coin,
        side=side,
        action="open",
        size=size_asset,
        entry_price=price,
        exit_price=None,
        pnl=None,
        pnl_pct=None,
        leverage=leverage,
        hl_status=order_result.get("status", "ok"),
    )
    session.add(trade)

    log_row = RiskOnLog(user_id=user.id, coin=coin, side=side)
    session.add(log_row)
    await session.commit()

    out["opened"] = True
    out["side"] = side
    logger.info("Risk-on position opened", user_id=user.id, coin=coin, side=side)

    if bot and user.telegram_id:
        try:
            await bot.send_message(
                user.telegram_id,
                f"⚡ <b>Risk-on</b>\n\nИсключительный день по {coin} — открыта позиция <b>{side.upper()}</b> "
                f"с плечом {leverage}x (размер ~{position_pct}% баланса).",
            )
        except Exception as e:
            logger.warning("Risk-on notify failed", error=str(e))

    return out
