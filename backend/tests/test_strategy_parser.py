"""Tests for strategy parser — schema validation and formatting."""

import json
import pytest
from unittest.mock import patch, MagicMock

from app.schemas.strategy import (
    ParsedStrategySchema,
    ConditionSchema,
    RuleSchema,
    RiskSchema,
    StrategyParseResponse,
)
from app.core.strategy_parser import format_strategy_for_display, parse_strategy


# ── Schema tests ─────────────────────────────────────────────────


def test_condition_schema_basic():
    """Basic condition should validate."""
    c = ConditionSchema(
        indicator="RSI",
        params={"period": 14},
        operator="<",
        value=30,
    )
    assert c.indicator == "RSI"
    assert c.value == 30


def test_condition_schema_cross_indicator():
    """Cross-indicator condition should validate."""
    c = ConditionSchema(
        indicator="EMA",
        params={"period": 21},
        operator=">",
        compare_to="EMA",
        compare_params={"period": 55},
    )
    assert c.compare_to == "EMA"


def test_rule_schema():
    """Rule with multiple conditions."""
    rule = RuleSchema(
        conditions=[
            ConditionSchema(indicator="RSI", params={"period": 14}, operator="<", value=20),
            ConditionSchema(indicator="EMA", params={"period": 21}, operator=">", compare_to="EMA", compare_params={"period": 55}),
        ],
        logic="AND",
    )
    assert len(rule.conditions) == 2
    assert rule.logic == "AND"


def test_risk_schema_defaults():
    """Risk schema should have sensible defaults."""
    r = RiskSchema()
    assert r.stop_loss_pct is None
    assert r.max_open_positions == 1


def test_risk_schema_bounds():
    """Risk schema should validate bounds."""
    r = RiskSchema(stop_loss_pct=5.0, take_profit_pct=10.0, max_open_positions=3)
    assert r.stop_loss_pct == 5.0
    assert r.max_open_positions == 3


def test_parsed_strategy_full():
    """Full strategy should validate correctly."""
    s = ParsedStrategySchema(
        name="BTC RSI Reversal",
        description="Long BTC on oversold RSI",
        asset="BTC",
        timeframe="1h",
        leverage=5,
        position_size_pct=10,
        entry_long=RuleSchema(
            conditions=[
                ConditionSchema(indicator="RSI", params={"period": 14}, operator="<", value=20),
            ],
            logic="AND",
        ),
        exit_long=RuleSchema(
            conditions=[
                ConditionSchema(indicator="RSI", params={"period": 14}, operator=">", value=70),
            ],
            logic="OR",
        ),
        risk=RiskSchema(stop_loss_pct=3.0),
    )
    assert s.name == "BTC RSI Reversal"
    assert s.asset == "BTC"
    assert s.entry_long is not None
    assert s.entry_short is None


def test_parsed_strategy_minimal():
    """Minimal valid strategy."""
    s = ParsedStrategySchema(
        name="Test",
        asset="ETH",
        timeframe="4h",
        entry_long=RuleSchema(
            conditions=[
                ConditionSchema(indicator="price", params={}, operator=">", value=3000),
            ],
        ),
    )
    assert s.leverage == 1
    assert s.position_size_pct == 10


# ── Format tests ─────────────────────────────────────────────────


def test_format_strategy_display():
    """format_strategy_for_display should return HTML text."""
    s = ParsedStrategySchema(
        name="BTC RSI",
        description="Test strategy",
        asset="BTC",
        timeframe="1h",
        leverage=5,
        entry_long=RuleSchema(
            conditions=[
                ConditionSchema(indicator="RSI", params={"period": 14}, operator="<", value=30),
            ],
        ),
        risk=RiskSchema(stop_loss_pct=3.0),
    )
    text = format_strategy_for_display(s)
    assert "BTC RSI" in text
    assert "BTC" in text
    assert "5x" in text
    assert "RSI" in text
    assert "3.0%" in text


# ── Parser mock tests ────────────────────────────────────────────


def _mock_openai_success():
    """Mock a successful OpenAI response."""
    response_json = {
        "success": True,
        "strategy": {
            "name": "BTC RSI Reversal",
            "description": "Long BTC when RSI oversold",
            "asset": "BTC",
            "timeframe": "1h",
            "leverage": 5,
            "position_size_pct": 10,
            "entry_long": {
                "conditions": [
                    {"indicator": "RSI", "params": {"period": 14}, "operator": "<", "value": 20}
                ],
                "logic": "AND"
            },
            "exit_long": {
                "conditions": [
                    {"indicator": "RSI", "params": {"period": 14}, "operator": ">", "value": 70}
                ],
                "logic": "OR"
            },
            "entry_short": None,
            "exit_short": None,
            "risk": {
                "stop_loss_pct": 3.0,
                "take_profit_pct": None,
                "max_open_positions": 1,
                "trailing_stop_pct": None
            }
        }
    }
    mock_choice = MagicMock()
    mock_choice.message.content = json.dumps(response_json)
    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    return mock_response


def _mock_openai_questions():
    """Mock an OpenAI response asking for clarification."""
    response_json = {
        "success": False,
        "questions": [
            "На каком активе торговать?",
            "Какой таймфрейм?",
        ]
    }
    mock_choice = MagicMock()
    mock_choice.message.content = json.dumps(response_json)
    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    return mock_response


def test_parse_strategy_success():
    """Successful parsing should return strategy."""
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = _mock_openai_success()

    with patch("app.core.strategy_parser.settings") as mock_settings:
        mock_settings.OPENAI_API_KEY = "test-key"
        with patch("app.core.strategy_parser.OpenAI", return_value=mock_client):
            result = parse_strategy("Торгуй BTC лонг 5x RSI < 20, стоп 3%")

    assert result.success is True
    assert result.strategy is not None
    assert result.strategy.name == "BTC RSI Reversal"
    assert result.strategy.asset == "BTC"
    assert result.strategy.leverage == 5


def test_parse_strategy_questions():
    """Vague prompt should return questions."""
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = _mock_openai_questions()

    with patch("app.core.strategy_parser.settings") as mock_settings:
        mock_settings.OPENAI_API_KEY = "test-key"
        with patch("app.core.strategy_parser.OpenAI", return_value=mock_client):
            result = parse_strategy("Торгуй что-нибудь прибыльное")

    assert result.success is False
    assert result.questions is not None
    assert len(result.questions) == 2


def test_parse_strategy_no_api_key():
    """Should raise RuntimeError without API key."""
    with patch("app.core.strategy_parser.settings") as mock_settings:
        mock_settings.OPENAI_API_KEY = ""
        with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
            parse_strategy("Test prompt")


# ── Normalization tests ──────────────────────────────────────────

from app.core.strategy_parser import _normalize_condition, _normalize_strategy, _parse_indicator_string


def test_normalize_value_dict_indicator():
    """Dict in value with 'indicator' → move to compare_to."""
    c = _normalize_condition({
        "indicator": "EMA", "params": {"period": 21}, "operator": "crosses_below",
        "value": {"indicator": "EMA", "params": {"period": 55}},
    })
    assert c is not None
    assert c["compare_to"] == "EMA"
    assert c["compare_params"] == {"period": 55}
    assert c["value"] is None


def test_normalize_value_string_indicator():
    """String like 'EMA 55' in value → parse to compare_to."""
    c = _normalize_condition({
        "indicator": "EMA", "params": {"period": 21}, "operator": "crosses_above",
        "value": "EMA 55",
    })
    assert c is not None
    assert c["compare_to"] == "EMA"
    assert c["compare_params"] == {"period": 55}
    assert c["value"] is None


def test_normalize_value_string_number():
    """String number in value → convert to float."""
    c = _normalize_condition({
        "indicator": "RSI", "params": {"period": 14}, "operator": "<",
        "value": "30",
    })
    assert c is not None
    assert c["value"] == 30.0


def test_normalize_risk_disguised_as_condition():
    """Risk params in conditions → skip."""
    c = _normalize_condition({
        "indicator": "price", "params": {}, "operator": "take_profit",
        "value": 5.0,
    })
    assert c is None


def test_normalize_dict_risk_in_value():
    """Risk dict in value → skip."""
    c = _normalize_condition({
        "indicator": "price", "params": {}, "operator": ">",
        "value": {"operator": "take_profit", "value": 5},
    })
    assert c is None


def test_normalize_strategy_empty_conditions():
    """Empty conditions list → null rule."""
    data = {
        "name": "Test", "asset": "BTC", "timeframe": "1h",
        "entry_long": {"conditions": [{"indicator": "RSI", "params": {"period": 14}, "operator": "<", "value": 30}], "logic": "AND"},
        "exit_short": {"conditions": [], "logic": "AND"},
    }
    _normalize_strategy(data)
    assert data["exit_short"] is None
    assert data["entry_long"] is not None


def test_parse_indicator_string():
    """Parse 'EMA 55' format."""
    result = _parse_indicator_string("EMA 55")
    assert result == ("EMA", {"period": 55})

    result = _parse_indicator_string("hello world")
    assert result is None
