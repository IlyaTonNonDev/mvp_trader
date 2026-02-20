"""
Risk Manager — pre-trade checks and position limits.

Every order must pass through risk checks before execution.
Prevents overexposure, duplicate positions, and excessive leverage.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import structlog

from app.core import hyperliquid as hl

logger = structlog.get_logger()


@dataclass
class RiskCheckResult:
    """Result of risk validation."""
    allowed: bool
    reason: str = ""
    size_usd: float = 0.0
    size_asset: float = 0.0


def check_before_open(
    address: str,
    coin: str,
    side: str,
    strategy: dict[str, Any],
) -> RiskCheckResult:
    """
    Run all risk checks before opening a position.

    Args:
        address: User's Hyperliquid address.
        coin: Asset to trade (BTC, ETH...).
        side: "long" or "short".
        strategy: Full strategy dict with risk params.

    Returns:
        RiskCheckResult — allowed=True if trade is OK.
    """
    risk = strategy.get("risk", {})
    max_positions = risk.get("max_open_positions", 1)
    position_size_pct = strategy.get("position_size_pct", 10.0)
    leverage = strategy.get("leverage", 1)

    # 1. Get balance
    balance_info = hl.get_balance(address)
    free_balance = balance_info.get("free_balance", 0.0)

    if free_balance < 1.0:
        return RiskCheckResult(
            allowed=False,
            reason=f"Недостаточный баланс: ${free_balance:.2f}",
        )

    # 2. Check existing positions
    open_positions = hl.get_open_positions(address)

    # Count positions for this strategy's asset
    same_coin_positions = [p for p in open_positions if p["coin"] == coin.upper()]
    if same_coin_positions:
        existing_side = "long" if same_coin_positions[0]["size"] > 0 else "short"
        if existing_side == side:
            return RiskCheckResult(
                allowed=False,
                reason=f"Уже есть открытая {side} позиция по {coin}",
            )

    # Check max positions
    if len(open_positions) >= max_positions:
        return RiskCheckResult(
            allowed=False,
            reason=f"Лимит позиций ({max_positions}) исчерпан",
        )

    # 3. Calculate position size
    size_usd = free_balance * (position_size_pct / 100)

    # Minimum order size check
    if size_usd < 10:
        return RiskCheckResult(
            allowed=False,
            reason=f"Размер позиции слишком мал: ${size_usd:.2f} (мин. $10)",
        )

    # 4. Get current price to convert to asset units
    price = hl.get_price(coin)
    if not price or price <= 0:
        return RiskCheckResult(
            allowed=False,
            reason=f"Не удалось получить цену {coin}",
        )

    # Size in asset units (accounting for leverage)
    size_asset = (size_usd * leverage) / price

    # Round to exchange-required precision (HL rejects wrong sz_decimals)
    sz_decimals = hl.get_sz_decimals(coin)
    size_asset = round(size_asset, sz_decimals)

    if size_asset <= 0:
        return RiskCheckResult(
            allowed=False,
            reason="Размер позиции округлился до 0",
        )

    logger.info(
        "Risk check passed",
        coin=coin,
        side=side,
        size_usd=round(size_usd, 2),
        size_asset=size_asset,
        leverage=leverage,
        free_balance=round(free_balance, 2),
    )

    return RiskCheckResult(
        allowed=True,
        size_usd=round(size_usd, 2),
        size_asset=size_asset,
    )


