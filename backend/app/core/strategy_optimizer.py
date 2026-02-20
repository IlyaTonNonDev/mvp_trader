"""
Strategy Optimizer — AI-powered strategy generation with backtesting.

Flow:
1. User says: "Составь лучшую стратегию для BTC за 90 дней"
2. GPT generates N different strategy variants (diverse indicators, timeframes)
3. Each variant is backtested on historical data
4. Results are ranked by combined score (P&L + Sharpe + win rate - drawdown)
5. The best strategy is returned to the user with full backtest report

This is the "mega-prompt" feature.
"""

from __future__ import annotations

import json
import re
import structlog
from dataclasses import dataclass, field
from typing import Any

from openai import OpenAI

from app.config import settings, LLM_MODEL
from app.schemas.strategy import ParsedStrategySchema
from app.core.strategy_parser import _extract_json, _normalize_strategy
from app.core.backtester import run_backtest, BacktestResult, format_backtest_result
from app.core.indicators import candles_to_dataframe
from app.core import hyperliquid as hl

logger = structlog.get_logger()

NUM_CANDIDATES = 6  # How many strategy variants to generate


OPTIMIZER_SYSTEM_PROMPT = """You are a quantitative trading strategy designer.

Your task: generate EXACTLY {num_candidates} DIFFERENT trading strategies as a JSON array.

DIRECTION: {direction_instruction}

Each strategy must:
1. Trade the asset: {asset}
2. Use a DIFFERENT combination of indicators and parameters
3. Be realistic and based on well-known trading approaches
4. Include proper risk management (stop-loss, take-profit)
5. Follow the DIRECTION instruction above

AVAILABLE INDICATORS (use only these):
- RSI: params {{"period": N}} — typical: 14, 7, 21
- EMA: params {{"period": N}} — typical: 9, 21, 50, 100, 200
- SMA: params {{"period": N}} — typical: 20, 50, 100, 200
- MACD: params {{"fast": 12, "slow": 26, "signal": 9, "component": "histogram"|"line"|"signal"}}
- Bollinger: params {{"period": 20, "std": 2.0, "band": "lower"|"upper"|"mid"}}
- ATR: params {{"period": N}} — for volatility
- StochRSI: params {{"period": 14, "smooth_k": 3, "smooth_d": 3}}
- Supertrend: params {{"period": 10, "multiplier": 3.0}}
- price: params {{}} — current close price
- volume: params {{}}

OPERATORS: <, >, <=, >=, ==, crosses_above, crosses_below

CONDITION FORMAT:
- Compare to number: {{"indicator": "RSI", "params": {{"period": 14}}, "operator": "<", "value": 30}}
- Compare to indicator: {{"indicator": "EMA", "params": {{"period": 21}}, "operator": "crosses_above", "value": null, "compare_to": "EMA", "compare_params": {{"period": 55}}}}

{approach_list}

{user_request}

RESPOND WITH ONLY a JSON object:
{{
  "strategies": [
    {json_example}
  ]
}}

CRITICAL RULES:
- Generate EXACTLY {num_candidates} strategies
- Each must have DIFFERENT indicators / parameters
- Set unused rules to null, NOT to {{"conditions": []}}
- "value" field is ONLY for numbers or null. NEVER put dicts or strings there
- Use "compare_to" and "compare_params" for cross-indicator comparisons
- Keep leverage reasonable (1-5x)
- Always include stop_loss_pct and take_profit_pct in risk
- STRICTLY follow the DIRECTION instruction"""


# ── Data classes ─────────────────────────────────────────────────


@dataclass
class CandidateResult:
    """A strategy candidate with its backtest result."""
    strategy: dict[str, Any]
    parsed: ParsedStrategySchema | None = None
    backtest: BacktestResult | None = None
    score: float = -999.0
    error: str | None = None


@dataclass
class OptimizationResult:
    """Full optimization result."""
    asset: str
    timeframe: str
    days: int
    candidates: list[CandidateResult] = field(default_factory=list)
    best: CandidateResult | None = None
    error: str | None = None


# ── Scoring ──────────────────────────────────────────────────────


def _compute_score(bt: BacktestResult) -> float:
    """
    Combined score to rank strategies.
    Higher is better.

    Components:
    - P&L contribution (40%)
    - Sharpe ratio (25%)
    - Win rate bonus (20%)
    - Drawdown penalty (15%)
    """
    if bt.total_trades == 0:
        return -999.0

    pnl_score = min(bt.total_pnl_pct, 100) * 0.4  # Cap extreme values
    sharpe_score = min(bt.sharpe_ratio, 5) * 5 * 0.25  # Normalize ~0-5 → 0-25
    winrate_score = bt.win_rate * 0.2  # 0-100 → 0-20
    dd_penalty = min(bt.max_drawdown_pct, 50) * 0.3  # 0-50 → 0-15

    return pnl_score + sharpe_score + winrate_score - dd_penalty


# ── Main optimizer ───────────────────────────────────────────────


def _detect_direction(text: str) -> str:
    """Detect trading direction from user request. Returns 'long', 'short', or 'both'."""
    low = text.lower()
    has_short = any(w in low for w in ("шорт", "short", "падени", "медвеж", "bearish", "sell", "продаж"))
    has_long = any(w in low for w in ("лонг", "long", "рост", "бычь", "bullish", "buy", "покупк"))

    if has_short and not has_long:
        return "short"
    if has_long and not has_short:
        return "long"
    return "both"


def _generate_candidates(
    asset: str,
    timeframe: str,
    user_request: str,
    num_candidates: int = NUM_CANDIDATES,
) -> list[dict]:
    """Ask GPT to generate N strategy variants."""
    if not settings.OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY is not set")

    client = OpenAI(api_key=settings.OPENAI_API_KEY)

    # Detect direction
    direction = _detect_direction(user_request)

    if direction == "short":
        direction_instruction = (
            "Generate SHORT (sell) strategies ONLY. "
            "All strategies must use entry_short/exit_short. Set entry_long and exit_long to null."
        )
        json_example = (
            '{\n'
            '      "name": "Strategy Name",\n'
            '      "description": "Brief description",\n'
            f'      "asset": "{asset}",\n'
            f'      "timeframe": "{timeframe}",\n'
            '      "leverage": 1,\n'
            '      "position_size_pct": 10,\n'
            '      "entry_long": null,\n'
            '      "exit_long": null,\n'
            '      "entry_short": {"conditions": [...], "logic": "AND"},\n'
            '      "exit_short": {"conditions": [...], "logic": "AND"},\n'
            '      "risk": {"stop_loss_pct": 3.0, "take_profit_pct": 5.0, "max_open_positions": 1}\n'
            '    }'
        )
        approach_list = (
            "STRATEGY APPROACHES for SHORT (bearish) — diversify across these:\n"
            "1. RSI overbought reversal (RSI > 70-80 → short entry)\n"
            "2. EMA/SMA death cross (fast EMA crosses below slow EMA)\n"
            "3. Bollinger upper band rejection (price > upper band → short)\n"
            "4. MACD bearish crossover (histogram goes negative)\n"
            "5. Supertrend bearish signal\n"
            "6. StochRSI overbought + EMA bearish\n"
            "7. Multi-indicator bearish confluence"
        )
        direction_label = "SHORT"
    elif direction == "long":
        direction_instruction = (
            "Generate LONG (buy) strategies ONLY. "
            "All strategies must use entry_long/exit_long. Set entry_short and exit_short to null."
        )
        json_example = (
            '{\n'
            '      "name": "Strategy Name",\n'
            '      "description": "Brief description",\n'
            f'      "asset": "{asset}",\n'
            f'      "timeframe": "{timeframe}",\n'
            '      "leverage": 1,\n'
            '      "position_size_pct": 10,\n'
            '      "entry_long": {"conditions": [...], "logic": "AND"},\n'
            '      "exit_long": {"conditions": [...], "logic": "AND"},\n'
            '      "entry_short": null,\n'
            '      "exit_short": null,\n'
            '      "risk": {"stop_loss_pct": 3.0, "take_profit_pct": 5.0, "max_open_positions": 1}\n'
            '    }'
        )
        approach_list = (
            "STRATEGY APPROACHES for LONG (bullish) — diversify across these:\n"
            "1. RSI oversold reversal (RSI < 20-30 → long entry)\n"
            "2. EMA/SMA golden cross (fast EMA crosses above slow EMA)\n"
            "3. Bollinger lower band bounce (price < lower band → long)\n"
            "4. MACD bullish crossover (histogram goes positive)\n"
            "5. Supertrend bullish signal\n"
            "6. StochRSI oversold + EMA bullish\n"
            "7. Multi-indicator bullish confluence"
        )
        direction_label = "LONG"
    else:
        direction_instruction = (
            "Generate a MIX of LONG and SHORT strategies. "
            "Some should use entry_long/exit_long, others entry_short/exit_short. "
            "Set unused direction rules to null."
        )
        json_example = (
            '{\n'
            '      "name": "Strategy Name",\n'
            '      "description": "Brief description",\n'
            f'      "asset": "{asset}",\n'
            f'      "timeframe": "{timeframe}",\n'
            '      "leverage": 1,\n'
            '      "position_size_pct": 10,\n'
            '      "entry_long": {"conditions": [...], "logic": "AND"},\n'
            '      "exit_long": {"conditions": [...], "logic": "AND"},\n'
            '      "entry_short": null,\n'
            '      "exit_short": null,\n'
            '      "risk": {"stop_loss_pct": 3.0, "take_profit_pct": 5.0, "max_open_positions": 1}\n'
            '    }'
        )
        approach_list = (
            "STRATEGY APPROACHES to diversify (use different ones for each strategy):\n"
            "1. RSI oversold/overbought reversal\n"
            "2. EMA/SMA crossover (golden cross / death cross)\n"
            "3. Bollinger Band squeeze/breakout\n"
            "4. MACD histogram crossover\n"
            "5. Supertrend follow\n"
            "6. StochRSI + EMA combination\n"
            "7. Multi-indicator (RSI + Bollinger, MACD + EMA, etc.)"
        )
        direction_label = "LONG+SHORT"

    prompt = OPTIMIZER_SYSTEM_PROMPT.format(
        asset=asset,
        timeframe=timeframe,
        num_candidates=num_candidates,
        user_request=f"User request: {user_request}" if user_request else "",
        direction_instruction=direction_instruction,
        json_example=json_example,
        approach_list=approach_list,
    )

    logger.info("Optimizer direction detected", direction=direction, asset=asset)

    response = client.chat.completions.create(
        model=LLM_MODEL,
        max_tokens=4000,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": prompt},
            {
                "role": "user",
                "content": (
                    f"Generate {num_candidates} diverse {direction_label} trading strategies "
                    f"for {asset} on {timeframe} timeframe. "
                    f"Make them very different from each other."
                ),
            },
        ],
    )

    raw = response.choices[0].message.content.strip()
    raw = _extract_json(raw)
    data = json.loads(raw)

    strategies = data.get("strategies", [])
    if not strategies:
        # Maybe GPT returned a flat strategy
        if "name" in data:
            strategies = [data]

    return strategies[:num_candidates]


def run_optimization(
    asset: str = "BTC",
    timeframe: str = "1h",
    days: int = 90,
    user_request: str = "",
    num_candidates: int = NUM_CANDIDATES,
    on_progress: Any = None,  # callback(step, total, message)
) -> OptimizationResult:
    """
    Generate and backtest multiple strategy candidates, return the best one.

    Args:
        asset: Trading pair (BTC, ETH, SOL...)
        timeframe: Candle timeframe (1h, 4h, 1d...)
        days: Backtest period
        user_request: Optional user description of preferences
        num_candidates: Number of strategies to generate
        on_progress: Optional callback for progress updates

    Returns:
        OptimizationResult with all candidates ranked + best one.
    """
    result = OptimizationResult(
        asset=asset,
        timeframe=timeframe,
        days=days,
    )

    # Step 1: Generate candidates via GPT
    try:
        raw_strategies = _generate_candidates(asset, timeframe, user_request, num_candidates)
    except Exception as e:
        result.error = f"Ошибка генерации стратегий: {str(e)[:200]}"
        return result

    if not raw_strategies:
        result.error = "AI не сгенерировал ни одной стратегии."
        return result

    # Step 2: Pre-fetch candle data ONCE (shared across all backtests)
    try:
        lookback_hours = days * 24
        candles = hl.get_candles(asset, timeframe, lookback_hours)
        base_df = candles_to_dataframe(candles)
        logger.info(
            "Candles pre-loaded for optimizer",
            asset=asset, timeframe=timeframe,
            candles=len(base_df), days=days,
        )
    except Exception as e:
        result.error = f"Ошибка загрузки свечей: {str(e)[:200]}"
        return result

    if base_df.empty:
        result.error = "Нет исторических данных для этого актива."
        return result

    # Step 3: Normalize, validate, and backtest each candidate
    for i, raw in enumerate(raw_strategies):
        candidate = CandidateResult(strategy=raw)

        try:
            # Normalize
            issues = _normalize_strategy(raw)

            # Validate with Pydantic
            parsed = ParsedStrategySchema(**raw)
            candidate.parsed = parsed
            candidate.strategy = raw  # Keep normalized version

            # Backtest using pre-loaded data
            bt = run_backtest(raw, coin=asset, timeframe=timeframe, days=days, preloaded_df=base_df)
            candidate.backtest = bt

            if bt.error:
                candidate.error = bt.error
                candidate.score = -999.0
            else:
                candidate.score = _compute_score(bt)

        except Exception as e:
            candidate.error = str(e)[:200]
            candidate.score = -999.0

        result.candidates.append(candidate)

        logger.info(
            "Candidate backtested",
            idx=i + 1,
            name=raw.get("name", "?"),
            score=candidate.score,
            trades=candidate.backtest.total_trades if candidate.backtest else 0,
        )

    # Step 3: Rank and pick the best
    valid = [c for c in result.candidates if c.score > -999]

    if valid:
        valid.sort(key=lambda c: c.score, reverse=True)
        result.best = valid[0]
    else:
        result.error = "Ни одна из стратегий не дала сделок за выбранный период."

    logger.info(
        "Optimization completed",
        asset=asset,
        total_candidates=len(result.candidates),
        valid_candidates=len(valid),
        best_score=result.best.score if result.best else None,
    )

    return result


# ── Formatting for Telegram ──────────────────────────────────────


def format_optimization_result(r: OptimizationResult) -> str:
    """Format the optimization result as HTML for Telegram."""
    if r.error:
        return f"❌ <b>Ошибка оптимизации:</b> {r.error}"

    lines = [
        f"🏆 <b>AI-оптимизация завершена!</b>\n",
        f"💎 Актив: <b>{r.asset}</b> | ⏱ {r.timeframe} | 📅 {r.days} дней",
        f"🔬 Протестировано стратегий: <b>{len(r.candidates)}</b>\n",
    ]

    # Show all candidates ranked
    valid = [c for c in r.candidates if c.score > -999]
    valid.sort(key=lambda c: c.score, reverse=True)

    lines.append("<b>📊 Рейтинг:</b>")
    for i, c in enumerate(valid):
        bt = c.backtest
        name = c.strategy.get("name", "?")[:25]
        medal = ["🥇", "🥈", "🥉"][i] if i < 3 else f" {i+1}."
        pnl = f"{bt.total_pnl_pct:+.2f}%" if bt else "N/A"
        wr = f"{bt.win_rate:.0f}%" if bt else "N/A"
        trades_count = bt.total_trades if bt else 0
        lines.append(f"{medal} {name} | {pnl} | WR {wr} | {trades_count} сд.")

    # Also list failed candidates
    failed = [c for c in r.candidates if c.score <= -999]
    if failed:
        lines.append(f"\n⚠️ Без сделок: {len(failed)} стратегий")

    # Show the best strategy details
    if r.best and r.best.backtest:
        lines.append("\n" + "─" * 30)
        lines.append(format_backtest_result(r.best.backtest))

    return "\n".join(lines)
