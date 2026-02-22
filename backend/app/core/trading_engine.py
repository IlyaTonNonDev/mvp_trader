"""
Trading Engine — deterministic strategy execution.

For each active strategy:
1. Fetch latest candles → compute indicators
2. Evaluate entry/exit conditions
3. If signal → run risk checks → place order on Hyperliquid
4. Log trade to DB, notify user via Telegram

Supports both wallet types:
- Generated wallet: signs with user's private key directly
- API wallet: signs via agent wallet with account_address
"""

from __future__ import annotations

from typing import Any

import structlog
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.models.wallet import Wallet
from app.models.strategy import Strategy
from app.models.trade import Trade
from app.core import hyperliquid as hl
from app.core.indicators import candles_to_dataframe, compute_strategy_indicators
from app.core.risk_manager import check_before_open
from app.core.wallet_manager import decrypt_private_key

logger = structlog.get_logger()


# ── Timeframe → check interval mapping ──────────────────────────

TIMEFRAME_SECONDS = {
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
}


def get_check_interval(timeframe: str) -> int:
    """How often to check this strategy (in seconds)."""
    return TIMEFRAME_SECONDS.get(timeframe, 3600)


# ── Condition evaluation (reuses indicators.py logic) ────────────

def _eval_conditions(df, conditions: list[dict], logic: str = "AND") -> bool:
    """Evaluate conditions on the latest bar."""
    from app.core.indicators import evaluate_condition

    if not conditions:
        return False

    results = [evaluate_condition(df, c) for c in conditions]

    if logic.upper() == "AND":
        return all(results)
    return any(results)


def _eval_rule(df, rule: dict | None) -> bool:
    """Evaluate a complete rule."""
    if not rule or not rule.get("conditions"):
        return False
    return _eval_conditions(df, rule["conditions"], rule.get("logic", "AND"))


# ── Core engine: process one strategy ────────────────────────────


async def process_strategy(
    strategy: Strategy,
    user: User,
    wallet: Wallet,
    session: AsyncSession,
    bot: Any = None,
) -> dict[str, Any]:
    """
    Process a single active strategy — check signals and execute trades.

    Args:
        strategy: The active Strategy ORM object.
        user: The User who owns the strategy.
        wallet: The user's Wallet for signing.
        session: DB session for recording trades.
        bot: Telegram Bot instance for notifications (optional).

    Returns:
        Dict with status info: {"action": "none"|"opened"|"closed", ...}
    """
    result = {"strategy_id": strategy.id, "action": "none", "error": None}

    coin = strategy.asset
    timeframe = strategy.timeframe
    rules = strategy.rules or {}
    risk = strategy.risk or {}

    entry_long = rules.get("entry_long")
    exit_long = rules.get("exit_long")
    entry_short = rules.get("entry_short")
    exit_short = rules.get("exit_short")

    # ── 1. Fetch candles and compute indicators ──
    try:
        lookback_hours = max(get_check_interval(timeframe) * 300 // 3600, 200)
        candles = hl.get_candles(coin, timeframe, lookback_hours)

        if not candles:
            result["error"] = "No candles"
            return result

        df = candles_to_dataframe(candles)
        if df.empty or len(df) < 50:
            result["error"] = "Not enough data"
            return result

        # Build a strategy dict for dynamic indicator computation
        strategy_dict_for_indicators = {
            "entry_long": entry_long,
            "exit_long": exit_long,
            "entry_short": entry_short,
            "exit_short": exit_short,
        }
        df = compute_strategy_indicators(df, strategy_dict_for_indicators)

    except Exception as e:
        result["error"] = f"Indicators error: {str(e)[:100]}"
        logger.error("Strategy indicators failed", strategy_id=strategy.id, error=str(e))
        return result

    # ── 2. Check current position ──
    address = wallet.address
    open_positions = hl.get_open_positions(address)
    coin_position = next((p for p in open_positions if p["coin"] == coin.upper()), None)

    has_position = coin_position is not None
    current_side = None
    if has_position:
        current_side = "long" if coin_position["size"] > 0 else "short"

    # ── 3. Decrypt private key ──
    try:
        private_key = decrypt_private_key(wallet.encrypted_key)
        account_address = address if wallet.wallet_type == "api_key" else None
    except Exception as e:
        result["error"] = f"Key decrypt error: {str(e)[:50]}"
        return result

    # ── 4. If in position → check exit ──
    if has_position:
        should_exit = False

        if current_side == "long" and _eval_rule(df, exit_long):
            should_exit = True
        elif current_side == "short" and _eval_rule(df, exit_short):
            should_exit = True

        # Also check stop-loss / take-profit via Hyperliquid position P&L
        if not should_exit and coin_position:
            entry_px = coin_position["entry_price"]
            current_px = float(df["close"].iloc[-1])
            leverage = strategy.leverage or 1

            if current_side == "long":
                pnl_pct = ((current_px - entry_px) / entry_px) * 100 * leverage
            else:
                pnl_pct = ((entry_px - current_px) / entry_px) * 100 * leverage

            sl = risk.get("stop_loss_pct")
            tp = risk.get("take_profit_pct")

            if sl and pnl_pct <= -sl:
                should_exit = True
                logger.info("Stop-loss triggered", strategy_id=strategy.id, pnl_pct=pnl_pct)
            elif tp and pnl_pct >= tp:
                should_exit = True
                logger.info("Take-profit triggered", strategy_id=strategy.id, pnl_pct=pnl_pct)

        if should_exit:
            try:
                logger.info(
                    "Closing position",
                    strategy_id=strategy.id,
                    strategy_name=strategy.name,
                    coin=coin,
                    side=current_side,
                    entry_price=coin_position["entry_price"],
                    current_px=float(df["close"].iloc[-1]),
                )
                close_result = hl.close_position(
                    private_key, coin, account_address,
                )

                closed_ok, close_error = hl.parse_order_result(close_result)
                current_px = float(df["close"].iloc[-1])
                entry_px = coin_position["entry_price"]
                leverage = strategy.leverage or 1
                size = abs(coin_position["size"])

                if current_side == "long":
                    pnl_pct = ((current_px - entry_px) / entry_px) * 100 * leverage
                else:
                    pnl_pct = ((entry_px - current_px) / entry_px) * 100 * leverage

                pnl_usd = (size * entry_px) * (pnl_pct / 100)

                if not closed_ok:
                    result["error"] = close_error or "Close not filled"
                    logger.warning(
                        "Close order rejected",
                        strategy_id=strategy.id,
                        coin=coin,
                        side=current_side,
                        entry_price=entry_px,
                        current_price=current_px,
                        size_asset=size,
                        error=close_error,
                    )
                    trade = Trade(
                        user_id=user.id,
                        strategy_id=strategy.id,
                        asset=coin,
                        side=current_side,
                        action="close",
                        size=size,
                        entry_price=entry_px,
                        exit_price=None,
                        pnl=None,
                        pnl_pct=None,
                        leverage=leverage,
                        hl_status=close_result.get("status", "rejected"),
                        error_message=(close_error or "")[:500],
                    )
                    session.add(trade)
                    await session.commit()
                    if bot and user.telegram_id and close_error:
                        await _notify(
                            bot, user.telegram_id,
                            f"❌ <b>Не удалось закрыть позицию {coin}</b>\n\n"
                            f"Причина: {close_error}",
                        )
                else:
                    trade = Trade(
                        user_id=user.id,
                        strategy_id=strategy.id,
                        asset=coin,
                        side=current_side,
                        action="close",
                        size=size,
                        entry_price=entry_px,
                        exit_price=current_px,
                        pnl=round(pnl_usd, 2),
                        pnl_pct=round(pnl_pct, 2),
                        leverage=leverage,
                        hl_status=close_result.get("status", "ok"),
                    )
                    session.add(trade)
                    await session.commit()

                    result["action"] = "closed"
                    result["side"] = current_side
                    result["pnl_pct"] = round(pnl_pct, 2)
                    result["pnl_usd"] = round(pnl_usd, 2)

                    if bot and user.telegram_id:
                        emoji = "✅" if pnl_pct > 0 else "❌"
                        await _notify(
                            bot, user.telegram_id,
                            f"{emoji} <b>Позиция закрыта</b>\n\n"
                            f"📊 {strategy.name}\n"
                            f"💎 {coin} {current_side.upper()}\n"
                            f"💰 P&L: <b>{pnl_pct:+.2f}%</b> (${pnl_usd:+.2f})\n"
                            f"📈 Вход: {entry_px} → Выход: {current_px}",
                        )

                    logger.info(
                        "Position closed",
                        strategy_id=strategy.id, coin=coin,
                        side=current_side, pnl_pct=round(pnl_pct, 2),
                    )

            except Exception as e:
                result["error"] = f"Close error: {str(e)[:100]}"
                logger.error("Failed to close position", strategy_id=strategy.id, error=str(e))

        return result

    # ── 5. If no position → check entry ──
    signal_side = None

    if entry_long and _eval_rule(df, entry_long):
        signal_side = "long"
    elif entry_short and _eval_rule(df, entry_short):
        signal_side = "short"

    if not signal_side:
        return result  # No signal

    # ── 6. Risk check ──
    strategy_dict = {
        "risk": risk,
        "position_size_pct": strategy.position_size_pct or 10.0,
        "leverage": strategy.leverage or 1,
    }

    risk_check = check_before_open(address, coin, signal_side, strategy_dict)

    if not risk_check.allowed:
        result["action"] = "blocked"
        result["reason"] = risk_check.reason
        logger.info(
            "Trade blocked by risk manager",
            strategy_id=strategy.id, reason=risk_check.reason,
        )
        return result

    # ── 7. Set leverage ──
    try:
        leverage = strategy.leverage or 1
        if leverage > 1:
            exchange = hl._get_exchange_from_key(private_key, account_address)
            exchange.update_leverage(leverage, coin.upper())
    except Exception as e:
        logger.warning("Failed to set leverage", error=str(e))

    # ── 8. Place order ──
    try:
        is_buy = signal_side == "long"
        order_result = hl.place_market_order(
            private_key=private_key,
            coin=coin,
            is_buy=is_buy,
            size=risk_check.size_asset,
            account_address=account_address,
        )

        current_px = float(df["close"].iloc[-1])
        filled, order_error = hl.parse_order_result(order_result)

        if not filled:
            result["error"] = order_error or "Order not filled"
            logger.warning(
                "Order rejected by exchange",
                strategy_id=strategy.id, coin=coin,
                error=order_error,
            )
            trade = Trade(
                user_id=user.id,
                strategy_id=strategy.id,
                asset=coin,
                side=signal_side,
                action="open",
                size=risk_check.size_asset,
                entry_price=0,
                hl_status=order_result.get("status", "rejected"),
                error_message=(order_error or "")[:500],
            )
            session.add(trade)
            await session.commit()
            if bot and user.telegram_id and order_error:
                await _notify(
                    bot, user.telegram_id,
                    f"❌ <b>Ордер по {coin} не исполнен</b>\n\n"
                    f"📊 {strategy.name}\n"
                    f"Причина: {order_error}\n\n"
                    f"Проверьте баланс и лимиты на Hyperliquid.",
                )
            return result

        # Order was filled — log and notify
        trade = Trade(
            user_id=user.id,
            strategy_id=strategy.id,
            asset=coin,
            side=signal_side,
            action="open",
            size=risk_check.size_asset,
            entry_price=current_px,
            leverage=strategy.leverage or 1,
            hl_status=order_result.get("status", "ok"),
        )
        session.add(trade)
        await session.commit()

        result["action"] = "opened"
        result["side"] = signal_side
        result["size"] = risk_check.size_asset
        result["price"] = current_px

        if bot and user.telegram_id:
            await _notify(
                bot, user.telegram_id,
                f"🚀 <b>Позиция открыта</b>\n\n"
                f"📊 {strategy.name}\n"
                f"💎 {coin} {signal_side.upper()}\n"
                f"📏 Размер: {risk_check.size_asset} (~${risk_check.size_usd})\n"
                f"💵 Цена: {current_px}\n"
                f"📊 Плечо: {strategy.leverage or 1}x",
            )

        logger.info(
            "Position opened",
            strategy_id=strategy.id, coin=coin,
            side=signal_side, size=risk_check.size_asset,
            price=current_px,
        )

    except Exception as e:
        result["error"] = f"Order error: {str(e)[:100]}"
        logger.error("Failed to open position", strategy_id=strategy.id, error=str(e))

        trade = Trade(
            user_id=user.id,
            strategy_id=strategy.id,
            asset=coin,
            side=signal_side,
            action="open",
            size=risk_check.size_asset,
            entry_price=0,
            hl_status="error",
            error_message=str(e)[:500],
        )
        session.add(trade)
        await session.commit()
        if bot and user.telegram_id:
            await _notify(
                bot, user.telegram_id,
                f"❌ <b>Ошибка открытия позиции</b>\n\n"
                f"📊 {strategy.name} | {coin}\n"
                f"Ошибка: {str(e)[:300]}",
            )

    return result


# ── Telegram notification helper ─────────────────────────────────


async def _notify(bot, telegram_id: int, text: str) -> None:
    """Send a notification to user, silently ignoring errors."""
    try:
        await bot.send_message(telegram_id, text, parse_mode="HTML")
    except Exception as e:
        logger.warning("Failed to notify user", telegram_id=telegram_id, error=str(e))
