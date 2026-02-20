"""
Technical indicators engine.

Converts raw OHLCV candles into a DataFrame enriched with indicators.
Uses pandas-ta under the hood.

Supported indicators:
- RSI, EMA, SMA, MACD, Bollinger Bands, ATR
- Stochastic RSI, Supertrend, Volume SMA
"""

from __future__ import annotations

from typing import Any

import pandas as pd
import pandas_ta_classic as ta
import structlog

from app.core import hyperliquid as hl

logger = structlog.get_logger()


def candles_to_dataframe(candles: list[dict[str, Any]]) -> pd.DataFrame:
    """
    Convert raw Hyperliquid candles to a pandas DataFrame.

    Args:
        candles: List of dicts with keys: t, o, h, l, c, v.

    Returns:
        DataFrame with columns: timestamp, open, high, low, close, volume.
    """
    if not candles:
        return pd.DataFrame()

    # Extract only needed OHLCV fields from candle dicts
    rows = []
    for c in candles:
        rows.append({
            "timestamp": c.get("t"),
            "open": c.get("o"),
            "high": c.get("h"),
            "low": c.get("l"),
            "close": c.get("c"),
            "volume": c.get("v"),
        })

    df = pd.DataFrame(rows)

    # Convert to numeric
    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
    df = df.set_index("timestamp")
    df = df.sort_index()
    return df


def compute_indicators(
    df: pd.DataFrame,
    rsi_period: int = 14,
    ema_short: int = 21,
    ema_long: int = 55,
    sma_period: int = 200,
    macd_fast: int = 12,
    macd_slow: int = 26,
    macd_signal: int = 9,
    bb_period: int = 20,
    bb_std: float = 2.0,
    atr_period: int = 14,
    stoch_rsi_period: int = 14,
    stoch_rsi_smooth_k: int = 3,
    stoch_rsi_smooth_d: int = 3,
    supertrend_period: int = 10,
    supertrend_multiplier: float = 3.0,
    volume_sma_period: int = 20,
) -> pd.DataFrame:
    """
    Add all technical indicators to the DataFrame.

    Args:
        df: DataFrame with OHLCV columns.
        *_period: Various indicator parameters.

    Returns:
        DataFrame with indicator columns added.
    """
    if df.empty or len(df) < 2:
        return df

    # RSI
    df[f"RSI_{rsi_period}"] = ta.rsi(df["close"], length=rsi_period)

    # EMA short & long
    df[f"EMA_{ema_short}"] = ta.ema(df["close"], length=ema_short)
    df[f"EMA_{ema_long}"] = ta.ema(df["close"], length=ema_long)

    # SMA
    if len(df) >= sma_period:
        df[f"SMA_{sma_period}"] = ta.sma(df["close"], length=sma_period)

    # MACD
    macd_result = ta.macd(df["close"], fast=macd_fast, slow=macd_slow, signal=macd_signal)
    if macd_result is not None and not macd_result.empty:
        for col in macd_result.columns:
            if col not in df.columns:
                df[col] = macd_result[col]

    # Bollinger Bands (pandas-ta-classic uses std)
    bb_result = ta.bbands(df["close"], length=bb_period, std=bb_std)
    if bb_result is not None and not bb_result.empty:
        for col in bb_result.columns:
            if col not in df.columns:
                df[col] = bb_result[col]

    # ATR
    df[f"ATR_{atr_period}"] = ta.atr(df["high"], df["low"], df["close"], length=atr_period)

    # Stochastic RSI
    stoch_result = ta.stochrsi(
        df["close"],
        length=stoch_rsi_period,
        rsi_length=stoch_rsi_period,
        k=stoch_rsi_smooth_k,
        d=stoch_rsi_smooth_d,
    )
    if stoch_result is not None and not stoch_result.empty:
        for col in stoch_result.columns:
            if col not in df.columns:
                df[col] = stoch_result[col]

    # Supertrend
    st_result = ta.supertrend(
        df["high"], df["low"], df["close"],
        length=supertrend_period,
        multiplier=supertrend_multiplier,
    )
    if st_result is not None and not st_result.empty:
        for col in st_result.columns:
            if col not in df.columns:
                df[col] = st_result[col]

    # Volume SMA
    if "volume" in df.columns:
        df[f"Volume_SMA_{volume_sma_period}"] = ta.sma(df["volume"], length=volume_sma_period)

    return df


def get_latest_indicators(
    df: pd.DataFrame,
) -> dict[str, Any]:
    """
    Extract the latest indicator values from a computed DataFrame.

    Returns:
        Dict with indicator names as keys and latest values.
        NaN values are replaced with None.
    """
    if df.empty:
        return {}

    latest = df.iloc[-1]
    result = {}

    for col in df.columns:
        if col in ("open", "high", "low", "close", "volume"):
            continue
        val = latest[col]
        if pd.isna(val):
            result[col] = None
        elif isinstance(val, float):
            result[col] = round(val, 4)
        else:
            result[col] = val

    return result


def get_coin_indicators(
    coin: str,
    timeframe: str = "1h",
    lookback_hours: int = 300,
) -> dict[str, Any]:
    """
    Full pipeline: fetch candles → compute indicators → return latest values.

    Args:
        coin: Asset symbol (e.g. "BTC").
        timeframe: Candle interval.
        lookback_hours: How many hours of history to fetch.

    Returns:
        {
            "coin": "BTC",
            "timeframe": "1h",
            "price": 97000.5,
            "indicators": {"RSI_14": 45.2, "EMA_21": 96800.0, ...}
        }
    """
    candles = hl.get_candles(coin, timeframe, lookback_hours)
    df = candles_to_dataframe(candles)

    if df.empty:
        return {"coin": coin, "timeframe": timeframe, "price": None, "indicators": {}}

    df = compute_indicators(df)
    indicators = get_latest_indicators(df)
    current_price = float(df["close"].iloc[-1])

    return {
        "coin": coin.upper(),
        "timeframe": timeframe,
        "price": round(current_price, 2),
        "indicators": indicators,
    }


def _collect_conditions(strategy: dict[str, Any]) -> list[dict]:
    """Extract all conditions from a strategy (entry_long, exit_long, entry_short, exit_short)."""
    conditions: list[dict] = []
    for key in ("entry_long", "exit_long", "entry_short", "exit_short"):
        rule = strategy.get(key)
        if rule and isinstance(rule, dict) and rule.get("conditions"):
            conditions.extend(rule["conditions"])
    return conditions


def _extract_indicator_requests(conditions: list[dict]) -> list[tuple[str, dict]]:
    """
    Extract unique (indicator_name, params) pairs from conditions.

    Returns a list of tuples: (indicator_name_lower, params_dict).
    """
    seen: set[str] = set()
    result: list[tuple[str, dict]] = []

    for cond in conditions:
        for ind_key, par_key in [("indicator", "params"), ("compare_to", "compare_params")]:
            name = cond.get(ind_key)
            if not name:
                continue
            params = cond.get(par_key) or {}
            # Create a hashable key from name + sorted params
            key = f"{name.lower()}|{sorted(params.items())}"
            if key not in seen:
                seen.add(key)
                result.append((name.lower(), dict(params)))

    return result


def compute_strategy_indicators(
    df: pd.DataFrame,
    strategy: dict[str, Any],
) -> pd.DataFrame:
    """
    Dynamically compute ONLY the indicators required by a strategy.

    Instead of computing a fixed set of indicators with default parameters,
    this reads the strategy's conditions and computes each indicator with
    the exact parameters specified.

    Args:
        df: DataFrame with OHLCV columns.
        strategy: Parsed strategy dict with entry_long/exit_long/entry_short/exit_short.

    Returns:
        DataFrame with all necessary indicator columns added.
    """
    if df.empty or len(df) < 2:
        return df

    conditions = _collect_conditions(strategy)
    requests = _extract_indicator_requests(conditions)

    for name, params in requests:
        try:
            _compute_single_indicator(df, name, params)
        except Exception as e:
            logger.warning(
                "Failed to compute indicator",
                indicator=name, params=params, error=str(e),
            )

    return df


def _compute_single_indicator(
    df: pd.DataFrame,
    name: str,
    params: dict,
) -> None:
    """
    Compute a single indicator and add its column(s) to the DataFrame.

    Skips if the target column already exists.
    """
    col = _resolve_column_name(name, params)

    # Skip if already computed
    if col in df.columns:
        return

    if name == "rsi":
        period = params.get("period", 14)
        series = ta.rsi(df["close"], length=period)
        if series is not None:
            df[f"RSI_{period}"] = series

    elif name == "ema":
        period = params.get("period", 21)
        series = ta.ema(df["close"], length=period)
        if series is not None:
            df[f"EMA_{period}"] = series

    elif name == "sma":
        period = params.get("period", 200)
        if len(df) >= period:
            series = ta.sma(df["close"], length=period)
            if series is not None:
                df[f"SMA_{period}"] = series

    elif name == "macd":
        fast = params.get("fast", 12)
        slow = params.get("slow", 26)
        signal = params.get("signal", 9)
        macd_result = ta.macd(df["close"], fast=fast, slow=slow, signal=signal)
        if macd_result is not None and not macd_result.empty:
            for c in macd_result.columns:
                if c not in df.columns:
                    df[c] = macd_result[c]

    elif name == "bollinger":
        period = params.get("period", 20)
        std = float(params.get("std", 2.0))
        bb_result = ta.bbands(df["close"], length=period, lower_std=std, upper_std=std)
        if bb_result is not None and not bb_result.empty:
            for c in bb_result.columns:
                if c not in df.columns:
                    df[c] = bb_result[c]

    elif name == "atr":
        period = params.get("period", 14)
        series = ta.atr(df["high"], df["low"], df["close"], length=period)
        if series is not None:
            df[f"ATR_{period}"] = series

    elif name == "stochrsi":
        period = params.get("period", 14)
        smooth_k = params.get("smooth_k", 3)
        smooth_d = params.get("smooth_d", 3)
        stoch_result = ta.stochrsi(
            df["close"],
            length=period,
            rsi_length=period,
            k=smooth_k,
            d=smooth_d,
        )
        if stoch_result is not None and not stoch_result.empty:
            for c in stoch_result.columns:
                if c not in df.columns:
                    df[c] = stoch_result[c]

    elif name == "supertrend":
        period = params.get("period", 10)
        multiplier = params.get("multiplier", 3.0)
        st_result = ta.supertrend(
            df["high"], df["low"], df["close"],
            length=period,
            multiplier=multiplier,
        )
        if st_result is not None and not st_result.empty:
            for c in st_result.columns:
                if c not in df.columns:
                    df[c] = st_result[c]

    elif name == "volume":
        # volume column already in df, nothing to compute
        pass

    elif name == "price":
        # close column already in df, nothing to compute
        pass

    else:
        logger.warning("Unknown indicator for dynamic computation", indicator=name)


def _resolve_column_name(indicator: str, params: dict) -> str:
    """Resolve indicator name + params to the actual DataFrame column name."""
    low = indicator.lower()
    period = params.get("period", 14)

    if low == "macd":
        component = params.get("component", "histogram")
        if component == "histogram":
            return f"MACDh_{params.get('fast', 12)}_{params.get('slow', 26)}_{params.get('signal', 9)}"
        elif component == "signal":
            return f"MACDs_{params.get('fast', 12)}_{params.get('slow', 26)}_{params.get('signal', 9)}"
        else:  # line
            return f"MACD_{params.get('fast', 12)}_{params.get('slow', 26)}_{params.get('signal', 9)}"
    elif low == "bollinger":
        band = params.get("band", "lower")
        bp = params.get("period", 20)
        bs = float(params.get("std", 2.0))
        # pandas-ta 0.4.71+ column format: BB{X}_{length}_{lower_std}_{upper_std}
        if band == "lower":
            return f"BBL_{bp}_{bs}_{bs}"
        elif band == "upper":
            return f"BBU_{bp}_{bs}_{bs}"
        elif band == "mid":
            return f"BBM_{bp}_{bs}_{bs}"
        return f"BBL_{bp}_{bs}_{bs}"
    elif low == "stochrsi":
        p = params.get("period", 14)
        k = params.get("smooth_k", 3)
        d = params.get("smooth_d", 3)
        component = params.get("component", "k")
        if component == "d":
            return f"STOCHRSId_{p}_{p}_{k}_{d}"
        return f"STOCHRSIk_{p}_{p}_{k}_{d}"
    elif low == "supertrend":
        sp = params.get("period", 10)
        sm = params.get("multiplier", 3.0)
        return f"SUPERT_{sp}_{sm}"
    elif low == "price":
        return "close"
    elif low == "volume":
        return "volume"
    else:
        # RSI, EMA, SMA, ATR etc. — pandas-ta uses uppercase column names
        return f"{indicator.upper()}_{period}"


def evaluate_condition(
    df: pd.DataFrame,
    condition: dict[str, Any],
) -> bool:
    """
    Evaluate a single trading condition against the latest indicator values.

    Used by the trading engine to check entry/exit rules.

    Args:
        df: DataFrame with computed indicators.
        condition: Dict like:
            {"indicator": "RSI", "params": {"period": 14}, "operator": "<", "value": 30}
            or cross-indicator:
            {"indicator": "EMA", "params": {"period": 21},
             "compare_to": "EMA", "compare_params": {"period": 55}, "operator": ">"}

    Returns:
        True if condition is met.
    """
    if df.empty:
        return False

    latest = df.iloc[-1]

    col_name = _resolve_column_name(condition["indicator"], condition.get("params", {}))

    if col_name not in latest.index and col_name != "close":
        logger.warning("Indicator column not found", col=col_name)
        return False

    left_val = float(latest[col_name]) if col_name in latest.index else float(latest["close"])
    operator = condition.get("operator", ">")

    # Comparison target
    if "compare_to" in condition and condition["compare_to"]:
        # Cross-indicator comparison (e.g. EMA_21 > EMA_55)
        compare_col = _resolve_column_name(condition["compare_to"], condition.get("compare_params", {}))

        if compare_col not in latest.index:
            logger.warning("Compare column not found", col=compare_col)
            return False

        right_val = float(latest[compare_col])
    else:
        right_val = float(condition.get("value", 0))

    # Evaluate
    if operator == ">":
        return left_val > right_val
    elif operator == "<":
        return left_val < right_val
    elif operator == ">=":
        return left_val >= right_val
    elif operator == "<=":
        return left_val <= right_val
    elif operator == "==":
        return abs(left_val - right_val) < 0.0001
    elif operator == "crosses_above":
        # Need previous value
        if len(df) < 2:
            return False
        prev = df.iloc[-2]
        prev_left = float(prev[col_name]) if col_name in prev.index else 0
        # For cross-comparisons, resolve the compare_to column name
        if condition.get("compare_to"):
            compare_col = _resolve_column_name(condition["compare_to"], condition.get("compare_params", {}))
            prev_right = float(prev[compare_col]) if compare_col in prev.index else right_val
        else:
            prev_right = right_val
        return prev_left <= prev_right and left_val > right_val
    elif operator == "crosses_below":
        if len(df) < 2:
            return False
        prev = df.iloc[-2]
        prev_left = float(prev[col_name]) if col_name in prev.index else 0
        if condition.get("compare_to"):
            compare_col = _resolve_column_name(condition["compare_to"], condition.get("compare_params", {}))
            prev_right = float(prev[compare_col]) if compare_col in prev.index else right_val
        else:
            prev_right = right_val
        return prev_left >= prev_right and left_val < right_val

    return False


def evaluate_rule(
    df: pd.DataFrame,
    rule: dict[str, Any] | None,
) -> bool:
    """
    Evaluate a complete rule (multiple conditions with AND/OR logic).

    Args:
        rule: Dict like:
            {
                "conditions": [...],
                "logic": "AND"  # or "OR"
            }

    Returns:
        True if the rule triggers.
    """
    if not rule or not rule.get("conditions"):
        return False

    logic = rule.get("logic", "AND").upper()
    results = [evaluate_condition(df, c) for c in rule["conditions"]]

    if logic == "AND":
        return all(results)
    elif logic == "OR":
        return any(results)

    return False
