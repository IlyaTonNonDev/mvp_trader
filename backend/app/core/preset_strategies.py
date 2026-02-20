"""
Готовые (пресетные) стратегии для движка и /optimize.

Соответствуют описаниям из top10-strategies-and-competitors.md и trading-strategies-list.md.
Формат правил совместим с strategy.rules и бэктестером (entry_long/exit_long, risk).
Уникальный id каждой стратегии используется для выбора в /optimize.
"""

from __future__ import annotations

from typing import Any

# Базовые поля по умолчанию для всех пресетов
_DEFAULT = {
    "asset": "BTC",
    "timeframe": "1h",
    "leverage": 5,
    "position_size_pct": 10.0,
    "risk": {
        "stop_loss_pct": 3.0,
        "take_profit_pct": 6.0,
        "max_open_positions": 1,
        "trailing_stop_pct": None,
    },
}


def _merge(base: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    """Слить базовые значения с переопределениями (глубокое слияние risk)."""
    out = {**base}
    for k, v in overrides.items():
        if k == "risk" and isinstance(v, dict) and isinstance(out.get("risk"), dict):
            out["risk"] = {**out["risk"], **v}
        else:
            out[k] = v
    return out


# ── 1. Interval (mean reversion по RSI) ─────────────────────────────
# Покупка в нижней зоне, продажа в верхней (аналог перцентилей через RSI), stop-loss.
PRESET_INTERVAL_MEAN_REVERSION = _merge(
    _DEFAULT,
    id="interval_mean_reversion",
    name="Interval (mean reversion)",
    description="Покупка при перепроданности (RSI низкий), продажа при перекупленности. Stop-loss.",
    entry_long={
        "conditions": [
            {"indicator": "RSI", "params": {"period": 14}, "operator": "<", "value": 30},
        ],
        "logic": "AND",
    },
    exit_long={
        "conditions": [
            {"indicator": "RSI", "params": {"period": 14}, "operator": ">", "value": 70},
        ],
        "logic": "AND",
    },
    entry_short={
        "conditions": [
            {"indicator": "RSI", "params": {"period": 14}, "operator": ">", "value": 70},
        ],
        "logic": "AND",
    },
    exit_short={
        "conditions": [
            {"indicator": "RSI", "params": {"period": 14}, "operator": "<", "value": 30},
        ],
        "logic": "AND",
    },
)

# ── 2. TP/SL + SMA + RSI (любой из сигналов) ───────────────────────
# Любой из: RSI, пересечение SMA. Выход по RSI или обратному пересечению.
PRESET_TP_SL_SMA_RSI = _merge(
    _DEFAULT,
    id="tp_sl_sma_rsi",
    name="TP/SL + SMA + RSI",
    description="Вход: RSI перепродан/перекуплен ИЛИ пересечение SMA. Выход по обратному сигналу.",
    entry_long={
        "conditions": [
            {"indicator": "RSI", "params": {"period": 14}, "operator": "<", "value": 30},
            {
                "indicator": "EMA",
                "params": {"period": 21},
                "operator": "crosses_above",
                "value": None,
                "compare_to": "EMA",
                "compare_params": {"period": 55},
            },
        ],
        "logic": "OR",
    },
    exit_long={
        "conditions": [
            {"indicator": "RSI", "params": {"period": 14}, "operator": ">", "value": 70},
            {
                "indicator": "EMA",
                "params": {"period": 21},
                "operator": "crosses_below",
                "value": None,
                "compare_to": "EMA",
                "compare_params": {"period": 55},
            },
        ],
        "logic": "OR",
    },
    entry_short={
        "conditions": [
            {"indicator": "RSI", "params": {"period": 14}, "operator": ">", "value": 70},
            {
                "indicator": "EMA",
                "params": {"period": 21},
                "operator": "crosses_below",
                "value": None,
                "compare_to": "EMA",
                "compare_params": {"period": 55},
            },
        ],
        "logic": "OR",
    },
    exit_short={
        "conditions": [
            {"indicator": "RSI", "params": {"period": 14}, "operator": "<", "value": 30},
            {
                "indicator": "EMA",
                "params": {"period": 21},
                "operator": "crosses_above",
                "value": None,
                "compare_to": "EMA",
                "compare_params": {"period": 55},
            },
        ],
        "logic": "OR",
    },
)

# ── 3. Grid (упрощённая заглушка: уровни по RSI) ──────────────────
# Полная сетка по цене — позже; пока уровни входа/выхода по осциллятору.
PRESET_GRID = _merge(
    _DEFAULT,
    id="grid",
    name="Grid (упрощённая)",
    description="Сеточная логика: вход при откате (RSI низкий), выход при росте. Полная сетка по цене — позже.",
    entry_long={
        "conditions": [
            {"indicator": "RSI", "params": {"period": 14}, "operator": "<", "value": 35},
        ],
        "logic": "AND",
    },
    exit_long={
        "conditions": [
            {"indicator": "RSI", "params": {"period": 14}, "operator": ">", "value": 65},
        ],
        "logic": "AND",
    },
    entry_short=None,
    exit_short=None,
)

# ── 4. Две скользящие средние (MA crossover) ────────────────────────
PRESET_MA_CROSSOVER = _merge(
    _DEFAULT,
    id="ma_crossover",
    name="MA Crossover",
    description="Покупка при пересечении короткой MA выше длинной, продажа при обратном.",
    entry_long={
        "conditions": [
            {
                "indicator": "EMA",
                "params": {"period": 21},
                "operator": "crosses_above",
                "value": None,
                "compare_to": "EMA",
                "compare_params": {"period": 55},
            },
        ],
        "logic": "AND",
    },
    exit_long={
        "conditions": [
            {
                "indicator": "EMA",
                "params": {"period": 21},
                "operator": "crosses_below",
                "value": None,
                "compare_to": "EMA",
                "compare_params": {"period": 55},
            },
        ],
        "logic": "AND",
    },
    entry_short={
        "conditions": [
            {
                "indicator": "EMA",
                "params": {"period": 21},
                "operator": "crosses_below",
                "value": None,
                "compare_to": "EMA",
                "compare_params": {"period": 55},
            },
        ],
        "logic": "AND",
    },
    exit_short={
        "conditions": [
            {
                "indicator": "EMA",
                "params": {"period": 21},
                "operator": "crosses_above",
                "value": None,
                "compare_to": "EMA",
                "compare_params": {"period": 55},
            },
        ],
        "logic": "AND",
    },
)

# ── 5. Bollinger Bands ────────────────────────────────────────────
# Закрытие выше верхней границы — покупка, ниже нижней — продажа.
PRESET_BOLLINGER = _merge(
    _DEFAULT,
    id="bollinger",
    name="Bollinger Bands",
    description="Покупка при закрытии выше верхней полосы, продажа ниже нижней. Period 20, deviation 2.",
    entry_long={
        "conditions": [
            {
                "indicator": "price",
                "params": {},
                "operator": ">",
                "value": None,
                "compare_to": "Bollinger",
                "compare_params": {"band": "upper", "period": 20, "std": 2.0},
            },
        ],
        "logic": "AND",
    },
    exit_long={
        "conditions": [
            {
                "indicator": "price",
                "params": {},
                "operator": "<",
                "value": None,
                "compare_to": "Bollinger",
                "compare_params": {"band": "mid", "period": 20, "std": 2.0},
            },
        ],
        "logic": "AND",
    },
    entry_short={
        "conditions": [
            {
                "indicator": "price",
                "params": {},
                "operator": "<",
                "value": None,
                "compare_to": "Bollinger",
                "compare_params": {"band": "lower", "period": 20, "std": 2.0},
            },
        ],
        "logic": "AND",
    },
    exit_short={
        "conditions": [
            {
                "indicator": "price",
                "params": {},
                "operator": ">",
                "value": None,
                "compare_to": "Bollinger",
                "compare_params": {"band": "mid", "period": 20, "std": 2.0},
            },
        ],
        "logic": "AND",
    },
)

# ── 6. RSI классический ───────────────────────────────────────────
PRESET_RSI = _merge(
    _DEFAULT,
    id="rsi",
    name="RSI",
    description="Классический RSI: лонг при RSI < 30, шорт при RSI > 70. Выход по обратным уровням.",
    entry_long={
        "conditions": [
            {"indicator": "RSI", "params": {"period": 14}, "operator": "<", "value": 30},
        ],
        "logic": "AND",
    },
    exit_long={
        "conditions": [
            {"indicator": "RSI", "params": {"period": 14}, "operator": ">", "value": 70},
        ],
        "logic": "AND",
    },
    entry_short={
        "conditions": [
            {"indicator": "RSI", "params": {"period": 14}, "operator": ">", "value": 70},
        ],
        "logic": "AND",
    },
    exit_short={
        "conditions": [
            {"indicator": "RSI", "params": {"period": 14}, "operator": "<", "value": 30},
        ],
        "logic": "AND",
    },
)

# ── 7. MACD ───────────────────────────────────────────────────────
# Тренд и момент разворота по гистограмме MACD (пересечение нуля).
PRESET_MACD = _merge(
    _DEFAULT,
    id="macd",
    name="MACD",
    description="Вход по гистограмме MACD: лонг при пересечении выше 0, шорт при пересечении ниже 0.",
    entry_long={
        "conditions": [
            {
                "indicator": "MACD",
                "params": {"fast": 12, "slow": 26, "signal": 9, "component": "histogram"},
                "operator": "crosses_above",
                "value": 0,
            },
        ],
        "logic": "AND",
    },
    exit_long={
        "conditions": [
            {
                "indicator": "MACD",
                "params": {"fast": 12, "slow": 26, "signal": 9, "component": "histogram"},
                "operator": "crosses_below",
                "value": 0,
            },
        ],
        "logic": "AND",
    },
    entry_short={
        "conditions": [
            {
                "indicator": "MACD",
                "params": {"fast": 12, "slow": 26, "signal": 9, "component": "histogram"},
                "operator": "crosses_below",
                "value": 0,
            },
        ],
        "logic": "AND",
    },
    exit_short={
        "conditions": [
            {
                "indicator": "MACD",
                "params": {"fast": 12, "slow": 26, "signal": 9, "component": "histogram"},
                "operator": "crosses_above",
                "value": 0,
            },
        ],
        "logic": "AND",
    },
)

# ── 8. ATR volatility breakout ─────────────────────────────────────
# Пробой диапазона: цена выше SMA (лонг), ниже SMA (шорт). Уровни стопов по ATR — в risk.
PRESET_ATR_BREAKOUT = _merge(
    _DEFAULT,
    id="atr_breakout",
    name="ATR Volatility Breakout",
    description="Пробой волатильности: лонг при цене выше SMA 20, шорт ниже. Стопы/тейк — в risk.",
    entry_long={
        "conditions": [
            {
                "indicator": "price",
                "params": {},
                "operator": ">",
                "value": None,
                "compare_to": "SMA",
                "compare_params": {"period": 20},
            },
        ],
        "logic": "AND",
    },
    exit_long={
        "conditions": [
            {
                "indicator": "price",
                "params": {},
                "operator": "<",
                "value": None,
                "compare_to": "SMA",
                "compare_params": {"period": 20},
            },
        ],
        "logic": "AND",
    },
    entry_short={
        "conditions": [
            {
                "indicator": "price",
                "params": {},
                "operator": "<",
                "value": None,
                "compare_to": "SMA",
                "compare_params": {"period": 20},
            },
        ],
        "logic": "AND",
    },
    exit_short={
        "conditions": [
            {
                "indicator": "price",
                "params": {},
                "operator": ">",
                "value": None,
                "compare_to": "SMA",
                "compare_params": {"period": 20},
            },
        ],
        "logic": "AND",
    },
)

# ── 9. Моментум / тренд-следование ─────────────────────────────────
# Покупка растущих (цена выше SMA), продажа падающих.
PRESET_MOMENTUM = _merge(
    _DEFAULT,
    id="momentum",
    name="Momentum (trend-following)",
    description="Следование тренду: лонг когда цена выше SMA, шорт когда ниже.",
    entry_long={
        "conditions": [
            {
                "indicator": "price",
                "params": {},
                "operator": ">",
                "value": None,
                "compare_to": "SMA",
                "compare_params": {"period": 50},
            },
        ],
        "logic": "AND",
    },
    exit_long={
        "conditions": [
            {
                "indicator": "price",
                "params": {},
                "operator": "<",
                "value": None,
                "compare_to": "SMA",
                "compare_params": {"period": 50},
            },
        ],
        "logic": "AND",
    },
    entry_short={
        "conditions": [
            {
                "indicator": "price",
                "params": {},
                "operator": "<",
                "value": None,
                "compare_to": "SMA",
                "compare_params": {"period": 50},
            },
        ],
        "logic": "AND",
    },
    exit_short={
        "conditions": [
            {
                "indicator": "price",
                "params": {},
                "operator": ">",
                "value": None,
                "compare_to": "SMA",
                "compare_params": {"period": 50},
            },
        ],
        "logic": "AND",
    },
)

# ── 10. StochRSI + EMA (скальпинг) ─────────────────────────────────
# Тренд по 50/100 EMA, вход по StochRSI (long: откат к EMA, StochRSI < 20). Используем StochRSI как осциллятор.
PRESET_STOCH_EMA = _merge(
    _DEFAULT,
    id="stoch_ema",
    name="StochRSI + EMA (скальпинг)",
    description="Тренд по EMA 50/100, вход по StochRSI: лонг при StochRSI < 20 и цена выше EMA 100.",
    entry_long={
        "conditions": [
            {"indicator": "StochRSI", "params": {"period": 14, "smooth_k": 3, "smooth_d": 3}, "operator": "<", "value": 20},
            {
                "indicator": "price",
                "params": {},
                "operator": ">",
                "value": None,
                "compare_to": "EMA",
                "compare_params": {"period": 100},
            },
        ],
        "logic": "AND",
    },
    exit_long={
        "conditions": [
            {"indicator": "StochRSI", "params": {"period": 14, "smooth_k": 3, "smooth_d": 3}, "operator": ">", "value": 80},
        ],
        "logic": "AND",
    },
    entry_short={
        "conditions": [
            {"indicator": "StochRSI", "params": {"period": 14, "smooth_k": 3, "smooth_d": 3}, "operator": ">", "value": 80},
            {
                "indicator": "price",
                "params": {},
                "operator": "<",
                "value": None,
                "compare_to": "EMA",
                "compare_params": {"period": 100},
            },
        ],
        "logic": "AND",
    },
    exit_short={
        "conditions": [
            {"indicator": "StochRSI", "params": {"period": 14, "smooth_k": 3, "smooth_d": 3}, "operator": "<", "value": 20},
        ],
        "logic": "AND",
    },
)

# ── Список всех пресетов для /optimize ────────────────────────────

PRESET_STRATEGIES: list[dict[str, Any]] = [
    PRESET_INTERVAL_MEAN_REVERSION,
    PRESET_TP_SL_SMA_RSI,
    PRESET_GRID,
    PRESET_MA_CROSSOVER,
    PRESET_BOLLINGER,
    PRESET_RSI,
    PRESET_MACD,
    PRESET_ATR_BREAKOUT,
    PRESET_MOMENTUM,
    PRESET_STOCH_EMA,
]


def get_preset_by_id(preset_id: str) -> dict[str, Any] | None:
    """Вернуть пресет по id или None."""
    for s in PRESET_STRATEGIES:
        if s.get("id") == preset_id:
            return s
    return None


def get_strategy_dict_for_engine(preset: dict[str, Any]) -> dict[str, Any]:
    """
    Преобразовать пресет в формат, ожидаемый движком и бэктестером.

    Убирает поле id, оставляет entry_long, exit_long, entry_short, exit_short, risk, asset, timeframe, leverage, position_size_pct, name.
    """
    return {
        "name": preset.get("name", "Preset"),
        "asset": preset.get("asset", "BTC"),
        "timeframe": preset.get("timeframe", "1h"),
        "leverage": preset.get("leverage", 5),
        "position_size_pct": preset.get("position_size_pct", 10.0),
        "entry_long": preset.get("entry_long"),
        "exit_long": preset.get("exit_long"),
        "entry_short": preset.get("entry_short"),
        "exit_short": preset.get("exit_short"),
        "risk": preset.get("risk", _DEFAULT["risk"]),
    }


def get_strategy_create_params(preset: dict[str, Any]) -> dict[str, Any]:
    """
    Параметры для создания записи Strategy из пресета (интеграция с движком).

    Возвращает словарь для Strategy(user_id=..., **params, status="draft", original_prompt="Preset:id").
    Движок затем обрабатывает стратегию по тем же rules/risk.
    """
    d = get_strategy_dict_for_engine(preset)
    rules = {
        k: d[k]
        for k in ("entry_long", "exit_long", "entry_short", "exit_short")
        if d.get(k) is not None
    }
    return {
        "name": d["name"],
        "description": preset.get("description", "") or "",
        "asset": d["asset"],
        "timeframe": d["timeframe"],
        "leverage": d["leverage"],
        "position_size_pct": d["position_size_pct"],
        "rules": rules,
        "risk": d["risk"],
    }
