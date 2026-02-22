"""
Backtesting engine.

Runs a parsed strategy against historical candle data and produces
a detailed performance report: trades list, P&L, win rate, max drawdown, Sharpe ratio.

Usage:
    result = run_backtest(strategy_dict, coin="BTC", timeframe="1h", days=90)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import pandas as pd
import structlog

from app.core.indicators import candles_to_dataframe, compute_indicators, compute_strategy_indicators, evaluate_condition
from app.core import hyperliquid as hl

logger = structlog.get_logger()


# ── Data classes ─────────────────────────────────────────────────


@dataclass
class BacktestTrade:
    """A single backtested trade."""
    side: str  # "long" or "short"
    entry_price: float
    exit_price: float
    entry_time: str
    exit_time: str
    pnl_pct: float
    pnl_usd: float
    bars_held: int


@dataclass
class BacktestResult:
    """Complete backtest result."""
    coin: str
    timeframe: str
    period_days: int
    strategy_name: str

    # Trades
    trades: list[BacktestTrade] = field(default_factory=list)
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0

    # Performance
    total_pnl_pct: float = 0.0
    annual_return_pct: float = 0.0
    win_rate: float = 0.0
    avg_win_pct: float = 0.0
    avg_loss_pct: float = 0.0
    max_drawdown_pct: float = 0.0
    sharpe_ratio: float = 0.0
    profit_factor: float = 0.0

    # Meta
    candles_analyzed: int = 0
    error: str | None = None


# ── Helpers ──────────────────────────────────────────────────────


def _timeframe_to_hours(tf: str) -> int:
    """Convert timeframe string to hours."""
    mapping = {
        "5m": 1, "15m": 1, "30m": 1,
        "1h": 1, "4h": 4, "1d": 24,
    }
    return mapping.get(tf, 1)


def _eval_conditions_at(df: pd.DataFrame, idx: int, conditions: list[dict]) -> bool:
    """Evaluate conditions at a specific row index using a slice of the DataFrame."""
    if idx < 1:
        return False
    # Use data up to (and including) the current bar
    sub_df = df.iloc[:idx + 1]
    for cond in conditions:
        if not evaluate_condition(sub_df, cond):
            return False
    return True


def _eval_rule_at(df: pd.DataFrame, idx: int, rule: dict | None) -> bool:
    """Evaluate a complete rule at a specific bar."""
    if not rule or not rule.get("conditions"):
        return False

    conditions = rule["conditions"]
    logic = rule.get("logic", "AND").upper()

    if logic == "AND":
        return _eval_conditions_at(df, idx, conditions)
    else:  # OR
        sub_df = df.iloc[:idx + 1]
        return any(evaluate_condition(sub_df, c) for c in conditions)


# ── Main backtester ──────────────────────────────────────────────


def run_backtest(
    strategy: dict[str, Any],
    coin: str | None = None,
    timeframe: str | None = None,
    days: int = 90,
    initial_balance: float = 10000.0,
    preloaded_df: pd.DataFrame | None = None,
) -> BacktestResult:
    """
    Run a backtest of a parsed strategy on historical data.

    Args:
        strategy: Parsed strategy dict with entry_long/exit_long/entry_short/exit_short/risk.
        coin: Override asset (default: from strategy).
        timeframe: Override timeframe (default: from strategy).
        days: Number of days of historical data.
        initial_balance: Starting balance in USD.
        preloaded_df: Optional pre-fetched OHLCV DataFrame (avoids re-downloading candles).

    Returns:
        BacktestResult with trades and performance metrics.
    """
    coin = coin or strategy.get("asset", "BTC")
    timeframe = timeframe or strategy.get("timeframe", "1h")
    name = strategy.get("name", "Unnamed Strategy")

    result = BacktestResult(
        coin=coin,
        timeframe=timeframe,
        period_days=days,
        strategy_name=name,
    )

    if preloaded_df is not None:
        # Use cached data — make a copy so indicator columns don't leak between strategies
        df = preloaded_df.copy()
    else:
        # Fetch historical candles
        lookback_hours = days * 24
        try:
            candles = hl.get_candles(coin, timeframe, lookback_hours)
        except Exception as e:
            result.error = f"Ошибка загрузки свечей: {str(e)[:200]}"
            return result

        if not candles:
            result.error = "Нет исторических данных для этого актива."
            return result

        df = candles_to_dataframe(candles)

    if df.empty:
        result.error = "Пустой DataFrame после обработки свечей."
        return result

    # Dynamically compute only the indicators used by this strategy
    df = compute_strategy_indicators(df, strategy)
    result.candles_analyzed = len(df)

    # Calculate actual period covered by fetched data
    if len(df) >= 2 and hasattr(df.index, 'min') and hasattr(df.index, 'max'):
        actual_span = (df.index.max() - df.index.min()).total_seconds() / 86400
        if actual_span > 0:
            result.period_days = round(actual_span, 1)

    # Strategy rules
    entry_long = strategy.get("entry_long")
    exit_long = strategy.get("exit_long")
    entry_short = strategy.get("entry_short")
    exit_short = strategy.get("exit_short")

    # Risk params
    risk = strategy.get("risk", {})
    stop_loss_pct = risk.get("stop_loss_pct")
    take_profit_pct = risk.get("take_profit_pct")
    leverage = strategy.get("leverage", 1)
    position_size_pct = strategy.get("position_size_pct", 10.0)

    # Simulation state
    balance = initial_balance
    position: dict | None = None  # {"side", "entry_price", "entry_idx", "size_usd"}
    trades: list[BacktestTrade] = []
    equity_curve: list[float] = []

    # Skip enough bars for indicators to warm up (longest period + buffer)
    # Find the first row where all indicators have non-NaN values
    warmup = 50  # minimum warmup
    for idx in range(warmup, min(len(df), 500)):
        row = df.iloc[idx]
        non_ohlcv = [c for c in df.columns if c not in ("open", "high", "low", "close", "volume")]
        if non_ohlcv and all(pd.notna(row[c]) for c in non_ohlcv):
            warmup = idx
            break
    start_idx = min(warmup, len(df) // 2)

    for i in range(start_idx, len(df)):
        row = df.iloc[i]
        price = float(row["close"])
        timestamp = str(row.name)

        # ── If in position, check exit ──
        if position is not None:
            side = position["side"]
            entry_price = position["entry_price"]

            # Calculate unrealized P&L
            if side == "long":
                pnl_pct = ((price - entry_price) / entry_price) * 100 * leverage
            else:
                pnl_pct = ((entry_price - price) / entry_price) * 100 * leverage

            should_exit = False
            exit_reason = ""

            # Check stop-loss
            if stop_loss_pct and pnl_pct <= -stop_loss_pct:
                should_exit = True
                exit_reason = "stop_loss"
                pnl_pct = -stop_loss_pct  # Cap at stop-loss

            # Check take-profit
            elif take_profit_pct and pnl_pct >= take_profit_pct:
                should_exit = True
                exit_reason = "take_profit"
                pnl_pct = take_profit_pct  # Cap at take-profit

            # Check exit rules
            elif side == "long" and _eval_rule_at(df, i, exit_long):
                should_exit = True
                exit_reason = "exit_signal"
            elif side == "short" and _eval_rule_at(df, i, exit_short):
                should_exit = True
                exit_reason = "exit_signal"

            if should_exit:
                size_usd = position["size_usd"]
                pnl_usd = size_usd * (pnl_pct / 100)
                balance += pnl_usd

                trade = BacktestTrade(
                    side=side,
                    entry_price=entry_price,
                    exit_price=price,
                    entry_time=str(df.index[position["entry_idx"]]),
                    exit_time=timestamp,
                    pnl_pct=round(pnl_pct, 2),
                    pnl_usd=round(pnl_usd, 2),
                    bars_held=i - position["entry_idx"],
                )
                trades.append(trade)
                position = None

        # ── If no position, check entry ──
        if position is None:
            # Check long entry
            if entry_long and _eval_rule_at(df, i, entry_long):
                size_usd = balance * (position_size_pct / 100)
                position = {
                    "side": "long",
                    "entry_price": price,
                    "entry_idx": i,
                    "size_usd": size_usd,
                }

            # Check short entry
            elif entry_short and _eval_rule_at(df, i, entry_short):
                size_usd = balance * (position_size_pct / 100)
                position = {
                    "side": "short",
                    "entry_price": price,
                    "entry_idx": i,
                    "size_usd": size_usd,
                }

        equity_curve.append(balance)

    # ── Calculate metrics ────────────────────────────────────────

    result.trades = trades
    result.total_trades = len(trades)

    if not trades:
        return result

    wins = [t for t in trades if t.pnl_pct > 0]
    losses = [t for t in trades if t.pnl_pct <= 0]

    result.winning_trades = len(wins)
    result.losing_trades = len(losses)
    result.win_rate = round((len(wins) / len(trades)) * 100, 1) if trades else 0
    result.total_pnl_pct = round(
        ((balance - initial_balance) / initial_balance) * 100, 2
    )

    # Annualized return: (1 + total_return) ^ (365 / actual_days) - 1
    actual_days = result.period_days  # Use real data span, not requested days
    if actual_days > 0:
        total_return = (balance - initial_balance) / initial_balance
        if total_return > -1:  # Avoid math errors if lost everything
            result.annual_return_pct = round(
                ((1 + total_return) ** (365 / actual_days) - 1) * 100, 1
            )

    result.avg_win_pct = round(
        sum(t.pnl_pct for t in wins) / len(wins), 2
    ) if wins else 0.0

    result.avg_loss_pct = round(
        sum(t.pnl_pct for t in losses) / len(losses), 2
    ) if losses else 0.0

    # Profit factor
    gross_profit = sum(t.pnl_usd for t in wins)
    gross_loss = abs(sum(t.pnl_usd for t in losses))
    result.profit_factor = round(
        gross_profit / gross_loss, 2
    ) if gross_loss > 0 else float("inf") if gross_profit > 0 else 0.0

    # Max drawdown
    if equity_curve:
        peak = equity_curve[0]
        max_dd = 0.0
        for eq in equity_curve:
            if eq > peak:
                peak = eq
            dd = ((peak - eq) / peak) * 100
            if dd > max_dd:
                max_dd = dd
        result.max_drawdown_pct = round(max_dd, 2)

    # Sharpe ratio (annualized, assuming hourly bars)
    if len(trades) >= 2:
        returns = [t.pnl_pct for t in trades]
        avg_return = sum(returns) / len(returns)
        std_return = math.sqrt(
            sum((r - avg_return) ** 2 for r in returns) / (len(returns) - 1)
        )
        if std_return > 0:
            # Annualize based on approximate trades per year
            bars_per_year = (365 * 24) / max(_timeframe_to_hours(timeframe), 1)
            trades_per_year = (len(trades) / result.candles_analyzed) * bars_per_year
            result.sharpe_ratio = round(
                (avg_return / std_return) * math.sqrt(max(trades_per_year, 1)), 2
            )

    logger.info(
        "Backtest completed",
        coin=coin,
        timeframe=timeframe,
        days=days,
        total_trades=result.total_trades,
        pnl_pct=result.total_pnl_pct,
        win_rate=result.win_rate,
    )

    return result


# ── Formatting for Telegram ──────────────────────────────────────


def format_backtest_result(r: BacktestResult) -> str:
    """Format backtest result as HTML for Telegram message."""
    if r.error:
        return f"❌ <b>Ошибка бэктеста:</b> {r.error}"

    if r.total_trades == 0:
        return (
            f"📊 <b>Бэктест: {r.strategy_name}</b>\n\n"
            f"💎 {r.coin} | {r.timeframe} | {r.period_days} дней\n"
            f"📈 Свечей проанализировано: {r.candles_analyzed}\n\n"
            f"⚠️ <b>Нет сделок за период.</b>\n"
            f"Условия входа не срабатывали."
        )

    pnl_emoji = "🟢" if r.total_pnl_pct >= 0 else "🔴"
    pf_text = f"{r.profit_factor}" if r.profit_factor != float("inf") else "∞"

    lines = [
        f"📊 <b>Бэктест: {r.strategy_name}</b>\n",
        f"💎 {r.coin} | {r.timeframe} | {r.period_days} дней",
        f"📈 Свечей: {r.candles_analyzed}\n",
        f"{pnl_emoji} <b>P&amp;L: {r.total_pnl_pct:+.2f}%</b> ({r.period_days}д)",
        f"📅 <b>Годовых: {r.annual_return_pct:+.1f}% APR</b>",
        f"📋 Сделок: {r.total_trades} (✅ {r.winning_trades} / ❌ {r.losing_trades})",
        f"🎯 Винрейт: <b>{r.win_rate}%</b>",
        f"📈 Средний профит: +{r.avg_win_pct:.2f}%",
        f"📉 Средний убыток: {r.avg_loss_pct:.2f}%",
        f"📊 Profit Factor: {pf_text}",
        f"⚡ Sharpe Ratio: {r.sharpe_ratio}",
        f"📉 Макс. просадка: {r.max_drawdown_pct:.2f}%",
    ]

    # Show last 5 trades
    if r.trades:
        lines.append("\n<b>Последние сделки:</b>")
        for t in r.trades[-5:]:
            emoji = "✅" if t.pnl_pct > 0 else "❌"
            lines.append(
                f"  {emoji} {t.side.upper()} | "
                f"{t.pnl_pct:+.2f}% | "
                f"${t.pnl_usd:+.2f} | "
                f"{t.bars_held} баров"
            )

    return "\n".join(lines)
