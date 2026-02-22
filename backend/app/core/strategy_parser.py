"""
Strategy parser — converts natural language prompts to structured trading rules via OpenAI API.

Flow:
1. User writes: "Торгуй BTC лонг 5x когда RSI < 20, закрывай при RSI > 70, стоп 3%"
2. We send this to GPT-4o-mini with a strict system prompt + JSON mode
3. GPT returns JSON matching ParsedStrategySchema
4. We normalize GPT quirks and validate with Pydantic
5. If GPT can't parse — it returns clarifying questions (no prompt charged)

Uses GPT-4o-mini (cheap & fast) for parsing.
"""

from __future__ import annotations

import html
import json
import re
import structlog
from openai import OpenAI

from app.config import settings, LLM_MODEL
from app.schemas.strategy import ParsedStrategySchema, StrategyParseResponse

logger = structlog.get_logger()

# Stricter system prompt with explicit cross-comparison examples
SYSTEM_PROMPT = """You are a trading strategy parser. Convert natural language into JSON.

CRITICAL: You MUST respond with ONLY a valid JSON object. No text before or after.

CONDITION FORMAT — there are TWO types:

Type 1 — Compare indicator to a NUMBER:
{"indicator": "RSI", "params": {"period": 14}, "operator": "<", "value": 30}

Type 2 — Compare indicator to ANOTHER INDICATOR (crosses, crossovers):
{"indicator": "EMA", "params": {"period": 21}, "operator": "crosses_above", "value": null, "compare_to": "EMA", "compare_params": {"period": 55}}

IMPORTANT for Type 2: use "compare_to" and "compare_params" fields, set "value" to null.
NEVER put a dict or string like "EMA 55" in the "value" field. "value" is ONLY for numbers or null.

AVAILABLE INDICATORS:
- RSI: params {"period": 14}
- EMA: params {"period": 21}
- SMA: params {"period": 200}
- MACD: params {"fast": 12, "slow": 26, "signal": 9, "component": "histogram"|"line"|"signal"}
- Bollinger: params {"period": 20, "std": 2.0, "band": "lower"|"upper"|"mid"}
- ATR: params {"period": 14}
- StochRSI: params {"period": 14, "smooth_k": 3, "smooth_d": 3}
- Supertrend: params {"period": 10, "multiplier": 3.0}
- price: params {} (current close price)
- volume: params {}

OPERATORS: <, >, <=, >=, ==, crosses_above, crosses_below

RISK MANAGEMENT goes ONLY in the "risk" object, NEVER as conditions:
"risk": {"stop_loss_pct": 3.0, "take_profit_pct": 5.0, "max_open_positions": 1, "trailing_stop_pct": null}

SUCCESS RESPONSE FORMAT:
{
  "success": true,
  "strategy": {
    "name": "Short name",
    "description": "Brief description",
    "asset": "BTC",
    "timeframe": "1h",
    "leverage": 5,
    "position_size_pct": 10,
    "entry_long": {"conditions": [...], "logic": "AND"},
    "exit_long": {"conditions": [...], "logic": "AND"},
    "entry_short": null,
    "exit_short": null,
    "risk": {"stop_loss_pct": 3.0, "take_profit_pct": null, "max_open_positions": 1, "trailing_stop_pct": null}
  }
}

Set entry_short/exit_short to null if user only wants long. Same for long if only short.
Set unused rule fields to null, NOT to {"conditions": []}.

"price above SMA 200" means: {"indicator": "price", "params": {}, "operator": ">", "value": null, "compare_to": "SMA", "compare_params": {"period": 200}}

NEED MORE INFO RESPONSE:
{"success": false, "questions": ["Question 1?", "Question 2?"]}

DEFAULTS: timeframe "1h", leverage 1, position_size_pct 10, max_open_positions 1.

CRITICAL RULES:
- NEVER add conditions the user didn't ask for. Only include what the user explicitly mentioned.
- If the user says "long" only — do NOT add short entries/exits.
- Do NOT invent extra indicators or crossovers unless the user explicitly mentions them.
- If something is ambiguous, ask a clarifying question instead of guessing.
- NEVER compare an indicator to itself (e.g. price < price is nonsensical).

UNSUPPORTED CONCEPTS — if the user asks for these, return clarifying questions WITH SPECIFIC SUGGESTIONS:
- "Price dropped X%" or "price change %" → NOT supported. Ask: "Падение цены на X% нельзя отслеживать напрямую. Выберите индикатор:\n• RSI < 30 — перепроданность\n• Цена ниже нижней полосы Боллинджера — сильное отклонение от средней\n• Цена ниже SMA 200 — цена ниже долгосрочной средней\n• Цена ниже EMA 21 — цена ниже краткосрочной средней"
- "Buy the dip" without specific indicators → ask with same suggestions as above.
- Multi-timeframe strategies → NOT supported. Ask: "Мульти-таймфрейм не поддерживается. Выберите один: 5m, 15m, 30m, 1h, 4h, 1d"

IMPORTANT: When asking clarifying questions, ALWAYS suggest specific alternatives with examples. Never ask vague questions like "What indicator?".

User writes in Russian or English. Parse both correctly."""


# ── JSON extraction ──────────────────────────────────────────────


def _extract_json(text: str) -> str:
    """Robustly extract JSON from LLM response."""
    text = text.strip()

    # 1. ```json ... ``` or ``` ... ```
    match = re.search(r'```(?:json)?\s*\n?(.*?)\n?\s*```', text, re.DOTALL)
    if match:
        return match.group(1).strip()

    # 2. First { ... last }
    first = text.find('{')
    last = text.rfind('}')
    if first != -1 and last > first:
        return text[first:last + 1]

    return text


# ── Normalization — fix all known GPT quirks ─────────────────────

KNOWN_INDICATORS = {
    "rsi", "ema", "sma", "macd", "bollinger", "atr",
    "stochrsi", "supertrend", "price", "volume",
}


def _parse_indicator_string(s: str) -> tuple[str, dict] | None:
    """
    Parse strings like 'EMA 55', 'SMA 200', 'RSI 14' into (indicator, params).
    Returns None if not recognizable.
    """
    parts = s.strip().split()
    if len(parts) == 2 and parts[0].lower() in KNOWN_INDICATORS:
        try:
            period = int(parts[1])
            return parts[0].upper(), {"period": period}
        except ValueError:
            pass
    # Just indicator name without number
    if len(parts) == 1 and parts[0].lower() in KNOWN_INDICATORS:
        return parts[0].upper(), {}
    return None


def _try_float(val) -> float | None:
    """Try to convert any value to float. Return None on failure."""
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        # Remove common suffixes like %, x, etc.
        cleaned = val.strip().rstrip('%').rstrip('x').strip()
        try:
            return float(cleaned)
        except (ValueError, TypeError):
            return None
    return None


def _normalize_condition(cond: dict) -> dict | None:
    """
    Fix ALL known GPT mistakes in condition format.

    Known issues:
    1. value is a dict {"indicator": "EMA", "params": {"period": 55}} → move to compare_to
    2. value is a dict {"operator": "take_profit", "value": 5} → skip (risk param)
    3. value is a string "EMA 55" → parse into compare_to
    4. value is a string number "30" → convert to float
    5. value is a list → skip
    6. indicator is missing or not a string → skip
    7. operator is missing → skip
    """
    # Must have indicator and operator
    if not isinstance(cond.get("indicator"), str):
        return None
    if not isinstance(cond.get("operator"), str):
        return None

    # Skip risk-management disguised as conditions
    op_lower = cond["operator"].lower()
    if op_lower in ("take_profit", "stop_loss", "trailing_stop"):
        return None

    indicator_lower = cond["indicator"].lower()
    if indicator_lower in ("take_profit", "stop_loss", "trailing_stop", "risk"):
        return None

    value = cond.get("value")

    # ── value is a dict ──
    if isinstance(value, dict):
        if "indicator" in value:
            # Cross-comparison: move to compare_to fields
            cond["compare_to"] = value.get("indicator")
            cond["compare_params"] = value.get("params", {})
            cond["value"] = None
        else:
            # Unknown dict (risk params, garbage) → skip condition
            return None

    # ── value is a list ──
    elif isinstance(value, list):
        cond["value"] = None

    # ── value is a string ──
    elif isinstance(value, str):
        # Try to parse as indicator reference: "EMA 55", "SMA 200"
        parsed_ind = _parse_indicator_string(value)
        if parsed_ind:
            cond["compare_to"] = parsed_ind[0]
            cond["compare_params"] = parsed_ind[1]
            cond["value"] = None
        else:
            # Try as number
            num = _try_float(value)
            if num is not None:
                cond["value"] = num
            else:
                # Unparseable string → skip condition
                return None

    # ── value is a number — ok ──
    elif isinstance(value, (int, float)):
        cond["value"] = float(value)

    # Ensure compare_to is a string if present
    ct = cond.get("compare_to")
    if ct is not None and not isinstance(ct, str):
        cond["compare_to"] = None
        cond["compare_params"] = None

    # Ensure params is a dict
    if not isinstance(cond.get("params"), dict):
        cond["params"] = {}
    if cond.get("compare_params") is not None and not isinstance(cond["compare_params"], dict):
        cond["compare_params"] = {}

    # Must have either value or compare_to — otherwise condition is incomplete
    if cond.get("value") is None and cond.get("compare_to") is None:
        return None

    # Reject self-comparison (e.g. price < price) — nonsensical
    if cond.get("compare_to") and cond["indicator"].lower() == cond["compare_to"].lower():
        ind_params = cond.get("params", {})
        cmp_params = cond.get("compare_params", {})
        if ind_params == cmp_params:
            return None

    return cond


_RULE_LABELS = {
    "entry_long": "Вход в LONG",
    "exit_long": "Выход из LONG",
    "entry_short": "Вход в SHORT",
    "exit_short": "Выход из SHORT",
}


def _normalize_strategy(data: dict) -> list[str]:
    """
    Normalize entire strategy dict from GPT to match our Pydantic schema.

    Returns a list of human-readable issues (incomplete conditions)
    that need user clarification. Empty list = all good.
    """
    issues: list[str] = []

    # Enforce minimum timeframe (1m not supported, upgrade to 5m)
    tf = data.get("timeframe", "1h")
    if tf == "1m":
        data["timeframe"] = "5m"

    # Ensure leverage is int
    lev = data.get("leverage")
    if isinstance(lev, str):
        data["leverage"] = int(_try_float(lev) or 1)
    elif isinstance(lev, float):
        data["leverage"] = int(lev)

    # Ensure position_size_pct is float
    psp = data.get("position_size_pct")
    if psp is not None:
        data["position_size_pct"] = _try_float(psp) or 10.0

    # Normalize risk — GPT sometimes puts numbers as strings
    risk = data.get("risk")
    if isinstance(risk, dict):
        for field in ("stop_loss_pct", "take_profit_pct", "trailing_stop_pct"):
            val = risk.get(field)
            if val is not None:
                risk[field] = _try_float(val)
        mop = risk.get("max_open_positions")
        if mop is not None:
            risk["max_open_positions"] = int(_try_float(mop) or 1)

    # Normalize rules
    for key in ("entry_long", "exit_long", "entry_short", "exit_short"):
        rule = data.get(key)

        # null / missing → None
        if rule is None:
            continue

        # Not a dict → drop
        if not isinstance(rule, dict):
            data[key] = None
            continue

        conditions = rule.get("conditions")

        # No conditions or empty list → null
        if not conditions or not isinstance(conditions, list):
            data[key] = None
            continue

        # Normalize each condition, track incomplete ones
        normalized = []
        for c in conditions:
            if not isinstance(c, dict):
                continue
            fixed = _normalize_condition(c)
            if fixed is not None:
                normalized.append(fixed)
            else:
                # Track what was dropped for user clarification
                ind = c.get("indicator", "?")
                op = c.get("operator", "?")
                val = c.get("value", "?")
                label = _RULE_LABELS.get(key, key)
                issues.append(
                    f"{label}: условие \"{ind} {op} {val}\" неполное — "
                    f"с чем сравнивать {ind}? (число или другой индикатор)"
                )

        if normalized:
            rule["conditions"] = normalized
        else:
            data[key] = None

    return issues


# ── Main parser ──────────────────────────────────────────────────


def parse_strategy(prompt: str) -> StrategyParseResponse:
    """
    Parse a natural language strategy prompt using OpenAI API.

    Uses JSON mode for guaranteed valid JSON output.
    """
    if not settings.OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY is not set in .env")

    client = OpenAI(api_key=settings.OPENAI_API_KEY)

    try:
        response = client.chat.completions.create(
            model=LLM_MODEL,
            max_tokens=2000,
            response_format={"type": "json_object"},  # Force JSON output
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
        )

        raw_text = response.choices[0].message.content.strip()
        raw_text = _extract_json(raw_text)
        parsed = json.loads(raw_text)

        # Check if LLM needs more info
        if not parsed.get("success", False):
            questions = parsed.get("questions", [
                "Укажите актив (BTC, ETH, SOL...)",
                "Укажите направление (лонг/шорт)",
                "Какой индикатор? (RSI, EMA, MACD...)",
            ])
            return StrategyParseResponse(success=False, questions=questions)

        # Normalize and validate
        strategy_data = parsed.get("strategy", {})
        issues = _normalize_strategy(strategy_data)

        # If there are incomplete conditions — ask user to clarify
        if issues:
            questions = [
                "AI не смог полностью разобрать некоторые условия:",
                *issues,
                "",
                "Уточните эти условия и отправьте описание ещё раз.",
            ]
            return StrategyParseResponse(success=False, questions=questions)

        strategy = ParsedStrategySchema(**strategy_data)

        logger.info(
            "Strategy parsed successfully",
            name=strategy.name,
            asset=strategy.asset,
            timeframe=strategy.timeframe,
        )

        return StrategyParseResponse(success=True, strategy=strategy)

    except json.JSONDecodeError as e:
        logger.error("LLM returned invalid JSON", error=str(e), raw=raw_text[:500])
        return StrategyParseResponse(
            success=False,
            error="AI не смог распознать стратегию.",
            questions=[
                "Укажите актив (BTC, ETH, SOL...)",
                "Укажите направление (лонг/шорт)",
                "Какой индикатор? (RSI, EMA, MACD...)",
                "Пример: BTC лонг 5x, вход RSI ниже 30, выход RSI выше 70, стоп 3%",
            ],
        )
    except Exception as e:
        logger.error("Strategy parsing failed", error=str(e), exc_info=True)
        return StrategyParseResponse(
            success=False,
            error=f"Ошибка парсинга: {str(e)[:200]}",
        )


# ── Display formatting ───────────────────────────────────────────


def _esc(text) -> str:
    """Escape HTML special characters for Telegram."""
    return html.escape(str(text))


def format_strategy_for_display(strategy: ParsedStrategySchema) -> str:
    """Format parsed strategy as human-readable HTML for Telegram."""
    lines = [
        f"📊 <b>{_esc(strategy.name)}</b>\n",
        f"📝 {_esc(strategy.description)}\n" if strategy.description else "",
        f"💎 Актив: <b>{_esc(strategy.asset)}</b>",
        f"⏱ Таймфрейм: <b>{_esc(strategy.timeframe)}</b>",
        f"📊 Плечо: <b>{strategy.leverage}x</b>",
        f"💰 Размер позиции: <b>{strategy.position_size_pct}%</b>",
        "",
    ]

    if strategy.entry_long:
        lines.append("🟢 <b>Вход в LONG:</b>")
        lines.append(_format_rule(strategy.entry_long))

    if strategy.exit_long:
        lines.append("🔴 <b>Выход из LONG:</b>")
        lines.append(_format_rule(strategy.exit_long))

    if strategy.entry_short:
        lines.append("🔴 <b>Вход в SHORT:</b>")
        lines.append(_format_rule(strategy.entry_short))

    if strategy.exit_short:
        lines.append("🟢 <b>Выход из SHORT:</b>")
        lines.append(_format_rule(strategy.exit_short))

    lines.append("")
    lines.append("⚠️ <b>Риск-менеджмент:</b>")
    if strategy.risk.stop_loss_pct:
        lines.append(f"  🛑 Стоп-лосс: {strategy.risk.stop_loss_pct}%")
    if strategy.risk.take_profit_pct:
        lines.append(f"  🎯 Тейк-профит: {strategy.risk.take_profit_pct}%")
    if strategy.risk.trailing_stop_pct:
        lines.append(f"  📏 Трейлинг-стоп: {strategy.risk.trailing_stop_pct}%")
    lines.append(f"  📊 Макс. позиций: {strategy.risk.max_open_positions}")

    return "\n".join(lines)


_OPERATOR_LABELS = {
    "<": "меньше",
    ">": "больше",
    "<=": "≤",
    ">=": "≥",
    "==": "равно",
    "crosses_above": "пересекает вверх ↑",
    "crosses_below": "пересекает вниз ↓",
}

_INDICATOR_LABELS = {
    "price": "Цена",
    "volume": "Объём",
    "rsi": "RSI",
    "ema": "EMA",
    "sma": "SMA",
    "macd": "MACD",
    "bollinger": "Боллинджер",
    "atr": "ATR",
    "stochrsi": "StochRSI",
    "supertrend": "Supertrend",
}


def _format_indicator(name: str, params: dict) -> str:
    """Format indicator name + params in a human-readable way."""
    label = _INDICATOR_LABELS.get(name.lower(), name)

    if not params:
        return label

    # Special formatting per indicator
    low = name.lower()

    if low == "bollinger":
        period = params.get("period", 20)
        std = params.get("std", 2.0)
        band = params.get("band", "")
        band_label = {"lower": "нижн.", "upper": "верхн.", "mid": "средн."}.get(band, "")
        return f"{label} {band_label}({period}, {std})"

    if low == "macd":
        comp = params.get("component", "line")
        comp_label = {"histogram": "гист.", "line": "линия", "signal": "сигнал"}.get(comp, comp)
        fast = params.get("fast", 12)
        slow = params.get("slow", 26)
        return f"{label} {comp_label}({fast}/{slow})"

    if low == "stochrsi":
        period = params.get("period", 14)
        k = params.get("smooth_k", 3)
        d = params.get("smooth_d", 3)
        return f"{label}({period}, K={k}, D={d})"

    if low == "supertrend":
        period = params.get("period", 10)
        mult = params.get("multiplier", 3.0)
        return f"{label}({period}, x{mult})"

    # Default: show period
    period = params.get("period", "")
    if period:
        return f"{label}({period})"
    return label


def _format_rule(rule) -> str:
    """Format a rule (conditions + logic) as readable text."""
    parts = []
    for c in rule.conditions:
        left = _format_indicator(c.indicator, c.params)
        op = _OPERATOR_LABELS.get(c.operator, _esc(c.operator))

        if c.compare_to:
            right = _format_indicator(c.compare_to, c.compare_params or {})
        elif c.value is not None:
            right = _esc(c.value)
        else:
            right = "?"
        parts.append(f"  • {_esc(left)} {op} {_esc(right)}")

    joiner = f" <b>{_esc(rule.logic)}</b>\n"
    return joiner.join(parts)
