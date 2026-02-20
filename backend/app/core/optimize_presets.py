"""
Оптимизация пресетов: бэктест всех готовых стратегий за 30 и 90 дней, расчёт APR, топ-5.

Используется командой /optimize (без аргументов): одна монета/таймфрейм из конфига
для честного сравнения. При ошибке по одной стратегии — не падать, помечать и показывать остальное.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import structlog

from app.config import OPTIMIZE_PRESET_COIN, OPTIMIZE_PRESET_TIMEFRAME
from app.core.preset_strategies import PRESET_STRATEGIES, get_strategy_dict_for_engine
from app.core.backtester import run_backtest, BacktestResult

logger = structlog.get_logger()


@dataclass
class PresetOptimizeRow:
    """Результат бэктеста одного пресета за оба периода."""
    preset_id: str
    name: str
    apr_30d: float | None  # None если ошибка
    apr_90d: float | None
    trades_30d: int = 0
    trades_90d: int = 0
    max_drawdown_90d: float | None = None
    error_30d: str | None = None
    error_90d: str | None = None


def run_preset_optimize(
    coin: str | None = None,
    timeframe: str | None = None,
    days_30: int = 30,
    days_90: int = 90,
    top_n: int = 5,
) -> list[PresetOptimizeRow]:
    """
    Прогнать бэктест по всем пресетам за 30 и 90 дней, вернуть строки с APR и метриками.

    Критерий сортировки для топа: средний APR по 30 и 90 дням (если один период с ошибкой — используется другой).
    """
    coin = coin or OPTIMIZE_PRESET_COIN
    timeframe = timeframe or OPTIMIZE_PRESET_TIMEFRAME
    rows: list[PresetOptimizeRow] = []

    for preset in PRESET_STRATEGIES:
        preset_id = preset.get("id", "")
        name = preset.get("name", preset_id)
        strategy_dict = get_strategy_dict_for_engine(preset)

        apr_30d: float | None = None
        apr_90d: float | None = None
        trades_30d = 0
        trades_90d = 0
        max_drawdown_90d: float | None = None
        error_30d: str | None = None
        error_90d: str | None = None

        try:
            r30: BacktestResult = run_backtest(
                strategy_dict,
                coin=coin,
                timeframe=timeframe,
                days=days_30,
            )
            if r30.error:
                error_30d = r30.error[:80]
            else:
                apr_30d = r30.annual_return_pct
                trades_30d = r30.total_trades
        except Exception as e:
            error_30d = str(e)[:80]
            logger.warning("Preset backtest 30d failed", preset_id=preset_id, error=str(e))

        try:
            r90: BacktestResult = run_backtest(
                strategy_dict,
                coin=coin,
                timeframe=timeframe,
                days=days_90,
            )
            if r90.error:
                error_90d = r90.error[:80]
            else:
                apr_90d = r90.annual_return_pct
                trades_90d = r90.total_trades
                max_drawdown_90d = r90.max_drawdown_pct
        except Exception as e:
            error_90d = str(e)[:80]
            logger.warning("Preset backtest 90d failed", preset_id=preset_id, error=str(e))

        rows.append(
            PresetOptimizeRow(
                preset_id=preset_id,
                name=name,
                apr_30d=apr_30d,
                apr_90d=apr_90d,
                trades_30d=trades_30d,
                trades_90d=trades_90d,
                max_drawdown_90d=max_drawdown_90d,
                error_30d=error_30d,
                error_90d=error_90d,
            )
        )

    # Сортировка: по среднему APR (30d и 90d); при отсутствии одного — по другому; ошибки в конец
    def sort_key(row: PresetOptimizeRow) -> tuple[bool, float]:
        has_err = (row.apr_30d is None and row.apr_90d is None)
        if has_err:
            return (True, -999.0)
        a30 = row.apr_30d if row.apr_30d is not None else 0.0
        a90 = row.apr_90d if row.apr_90d is not None else 0.0
        if row.apr_30d is not None and row.apr_90d is not None:
            avg = (a30 + a90) / 2
        else:
            avg = a30 if row.apr_30d is not None else a90
        return (False, -avg)

    rows.sort(key=sort_key)
    return rows[:top_n]


def format_optimize_top_message(
    rows: list[PresetOptimizeRow],
    coin: str,
    timeframe: str,
) -> str:
    """Форматировать топ стратегий для сообщения в Telegram (HTML)."""
    lines = [
        f"📊 <b>Топ-5 стратегий по APR</b> ({coin}, {timeframe})",
        "",
    ]
    for i, r in enumerate(rows, 1):
        apr30 = f"{r.apr_30d:+.1f}%" if r.apr_30d is not None else ("⚠️ " + (r.error_30d or "—")[:20])
        apr90 = f"{r.apr_90d:+.1f}%" if r.apr_90d is not None else ("⚠️ " + (r.error_90d or "—")[:20])
        dd = f"{r.max_drawdown_90d:.1f}%" if r.max_drawdown_90d is not None else "—"
        lines.append(
            f"{i}. <b>{r.name}</b>\n"
            f"   APR 30d: {apr30} · APR 90d: {apr90}\n"
            f"   Сделок: {r.trades_30d}/{r.trades_90d} · Просадка 90d: {dd}"
        )
    lines.append("")
    lines.append("<i>Критерий: средний APR за 30 и 90 дней.</i>")
    return "\n".join(lines)
