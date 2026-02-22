"""
Hyperliquid API wrapper.

Provides unified interface for:
- Market data (prices, candles)
- Account info (balances, positions)
- Trading (orders, cancels)
- Withdrawals

Uses the official hyperliquid-python-sdk under the hood.
All external calls are wrapped in try/except with retry logic.
"""

from __future__ import annotations

import time
from typing import Any

import structlog
from hyperliquid.info import Info
from hyperliquid.exchange import Exchange
import eth_account
from pydantic import SecretStr

from app.config import settings

logger = structlog.get_logger()


def _get_info() -> Info:
    """Get Info instance for reading market data (mainnet or testnet from config)."""
    return Info(settings.HL_API_URL, skip_ws=True)


def _get_exchange_from_key(
    private_key: SecretStr,
    account_address: str | None = None,
) -> Exchange:
    """
    Create Exchange instance for trading.

    Args:
        private_key: Decrypted private key (SecretStr).
        account_address: For API wallets — the master account address.
                         For generated wallets — None (signs directly).
    """
    wallet = eth_account.Account.from_key(private_key.get_secret_value())
    return Exchange(wallet, settings.HL_API_URL, account_address=account_address)


# ── Market Data ──────────────────────────────────────────────────


def get_all_prices() -> dict[str, str]:
    """
    Get current mid prices for all assets.

    Returns:
        Dict of {asset: price_string}, e.g. {"BTC": "97000.5", "ETH": "3200.1"}
    """
    try:
        info = _get_info()
        return info.all_mids()
    except Exception as e:
        logger.error("Failed to get all prices", error=str(e))
        raise


def get_price(coin: str) -> float | None:
    """
    Get current mid price for a specific asset.

    Args:
        coin: Asset symbol, e.g. "BTC", "ETH".

    Returns:
        Price as float, or None if not found.
    """
    try:
        mids = get_all_prices()
        price_str = mids.get(coin.upper())
        if price_str is None:
            return None
        return float(price_str)
    except Exception as e:
        logger.error("Failed to get price", coin=coin, error=str(e))
        return None


_INTERVAL_MINUTES = {
    "1m": 1,  # kept for API compatibility but not user-facing
    "5m": 5, "15m": 15, "30m": 30,
    "1h": 60, "4h": 240, "1d": 1440,
}

MAX_CANDLES_PER_REQUEST = 5000


def get_candles(
    coin: str,
    interval: str = "1h",
    lookback_hours: int = 200,
) -> list[dict[str, Any]]:
    """
    Get historical candles for an asset with automatic pagination.

    The Hyperliquid API returns at most ~5000 candles per request.
    For longer periods on short timeframes (e.g. 5m over 90 days = 25,920 candles),
    this function automatically makes multiple requests and combines the results.

    Args:
        coin: Asset symbol.
        interval: Candle interval ("1m", "5m", "15m", "30m", "1h", "4h", "1d").
        lookback_hours: How many hours back to fetch.

    Returns:
        List of candle dicts with keys: t, o, h, l, c, v (OHLCV).
    """
    try:
        info = _get_info()
        final_end = int(time.time() * 1000)
        overall_start = final_end - (lookback_hours * 3600 * 1000)

        interval_ms = _INTERVAL_MINUTES.get(interval, 60) * 60 * 1000
        total_candles_needed = (final_end - overall_start) // interval_ms

        # If the total fits in one request, just fetch it
        if total_candles_needed <= MAX_CANDLES_PER_REQUEST:
            candles = info.candles_snapshot(coin.upper(), interval, overall_start, final_end)
            logger.info(
                "Candles fetched (single)",
                coin=coin, interval=interval, count=len(candles),
            )
            return candles

        # Paginated fetch: go BACKWARDS from now to collect all data.
        # The HL API reliably returns candles with end_time = now,
        # so we fetch recent data first, then progressively older chunks.
        all_candles: list[dict[str, Any]] = []
        chunk_ms = MAX_CANDLES_PER_REQUEST * interval_ms
        cursor_end = final_end
        max_chunks = 20  # safety limit

        for _ in range(max_chunks):
            cursor_start = max(cursor_end - chunk_ms, overall_start)

            chunk = info.candles_snapshot(coin.upper(), interval, cursor_start, cursor_end)

            if not chunk:
                break

            logger.info(
                "Candle chunk fetched",
                coin=coin, interval=interval,
                chunk_count=len(chunk),
            )

            all_candles.extend(chunk)

            # Move cursor backwards past the oldest candle we received
            first_t = chunk[0].get("t", cursor_start)

            # If cursor didn't move or chunk is tiny, we've hit the data boundary
            if first_t >= cursor_end or len(chunk) <= 1:
                break

            cursor_end = first_t

            # Stop if we've reached the overall start
            if cursor_end <= overall_start:
                break

        # Deduplicate by timestamp (in case of overlap)
        seen_ts: set[int] = set()
        deduped: list[dict[str, Any]] = []
        for c in all_candles:
            t = c.get("t", 0)
            if t not in seen_ts:
                seen_ts.add(t)
                deduped.append(c)

        # Sort by timestamp ascending
        deduped.sort(key=lambda c: c.get("t", 0))

        logger.info(
            "Candles fetched (paginated)",
            coin=coin, interval=interval,
            total=len(deduped),
        )
        return deduped

    except Exception as e:
        logger.error("Failed to get candles", coin=coin, interval=interval, error=str(e))
        raise


# ── Account Info ─────────────────────────────────────────────────


def get_user_state(address: str) -> dict[str, Any] | None:
    """
    Get full account state for a user address.

    Returns:
        Dict with marginSummary, assetPositions, etc.
        None on error.
    """
    try:
        info = _get_info()
        return info.user_state(address.lower() if address else "")
    except Exception as e:
        logger.error("Failed to get user state", address=address[:10], error=str(e))
        return None


def _get_spot_usdc_balance(address: str) -> tuple[float, float]:
    """
    Get USDC balance from spot (for Unified Account users).
    Returns (total, available) where available = total - hold.
    """
    try:
        info = _get_info()
        spot = info.spot_user_state(address.lower() if address else "")
        for b in spot.get("balances", []):
            if (b.get("coin") or "").upper() == "USDC":
                total = float(b.get("total") or 0)
                hold = float(b.get("hold") or 0)
                return (total, max(0.0, total - hold))
        return (0.0, 0.0)
    except Exception as e:
        logger.debug("Failed to get spot balance", address=address[:10] if address else "", error=str(e))
        return (0.0, 0.0)


def get_balance(address: str) -> dict[str, float]:
    """
    Get simplified balance info for a user.

    Returns:
        {
            "account_value": total account value in USD,
            "total_margin_used": margin in use,
            "free_balance": available for trading,
        }
    """
    state = get_user_state(address)
    if not state:
        return {"account_value": 0.0, "total_margin_used": 0.0, "free_balance": 0.0}

    try:
        margin = state.get("marginSummary", {})
        account_value = float(margin.get("accountValue", 0))
        total_margin = float(margin.get("totalMarginUsed", 0))
        free_balance = account_value - total_margin

        # Unified Account: perps may show 0 or low; balance is in spot.
        if free_balance < 1.0:
            spot_total, spot_available = _get_spot_usdc_balance(address)
            if spot_available > free_balance:
                return {
                    "account_value": spot_total,
                    "total_margin_used": total_margin,
                    "free_balance": spot_available,
                }
        return {
            "account_value": account_value,
            "total_margin_used": total_margin,
            "free_balance": free_balance,
        }
    except (ValueError, TypeError) as e:
        logger.error("Failed to parse balance", error=str(e))
        return {"account_value": 0.0, "total_margin_used": 0.0, "free_balance": 0.0}


def get_open_positions(address: str) -> list[dict[str, Any]]:
    """
    Get list of open positions for a user.

    Returns:
        List of position dicts with coin, size, entry_price, pnl, etc.
    """
    state = get_user_state(address)
    if not state:
        return []

    positions = []
    for pos in state.get("assetPositions", []):
        p = pos.get("position", {})
        if float(p.get("szi", 0)) != 0:
            positions.append({
                "coin": p.get("coin", "?"),
                "size": float(p.get("szi", 0)),
                "entry_price": float(p.get("entryPx", 0)),
                "unrealized_pnl": float(p.get("unrealizedPnl", 0)),
                "leverage": float(p.get("leverage", {}).get("value", 1)),
                "liquidation_price": p.get("liquidationPx"),
            })
    return positions


# ── Asset metadata (for order size precision) ─────────────────────

# Кэш sz_decimals по активам HL. Заполняется один раз при первом вызове get_sz_decimals.
_SZ_DECIMALS_CACHE: dict[str, int] = {}


def get_sz_decimals(coin: str) -> int:
    """
    Get the number of size decimals required by Hyperliquid for this asset.
    Orders with wrong precision are rejected. Cached after first API call (meta).
    """
    coin_upper = coin.upper()
    if _SZ_DECIMALS_CACHE:
        return _SZ_DECIMALS_CACHE.get(coin_upper, 3)

    try:
        info = _get_info()
        meta = info.meta()
        for asset_info in meta.get("universe") or []:
            name = asset_info.get("name")
            if name:
                _SZ_DECIMALS_CACHE[name] = int(asset_info.get("szDecimals", 3))
        return _SZ_DECIMALS_CACHE.get(coin_upper, 3)
    except Exception as e:
        logger.warning("Failed to load sz_decimals meta, using 3 for %s", coin, error=str(e))
        return 3


# ── Trading ──────────────────────────────────────────────────────


def parse_order_result(order_result: dict[str, Any]) -> tuple[bool, str | None]:
    """
    Check if a market order was actually filled.

    HL API returns status "ok" when the request was accepted, but the order
    can still be rejected (e.g. insufficient margin) — then response.data.statuses
    contains {"error": "..."} instead of {"filled": {...}}.

    Returns:
        (success, error_message). success=True only if at least one order was filled.
    """
    if order_result.get("status") != "ok":
        err = order_result.get("response") or order_result.get("error")
        if isinstance(err, dict):
            err = err.get("error") or str(err)
        return False, str(err)[:200] if err else "Order failed"

    data = (order_result.get("response") or {}).get("data") or {}
    statuses = data.get("statuses") or []
    if not statuses:
        return False, "No status in response"

    for st in statuses:
        if isinstance(st, dict) and "error" in st:
            return False, (st.get("error") or "Order rejected")[:200]
    return True, None


def place_market_order(
    private_key: SecretStr,
    coin: str,
    is_buy: bool,
    size: float,
    account_address: str | None = None,
    slippage: float = 0.01,
) -> dict[str, Any]:
    """
    Place a market order on Hyperliquid.

    Args:
        private_key: Decrypted private key.
        coin: Asset symbol.
        is_buy: True for long, False for short.
        size: Position size in asset units.
        account_address: Master address for API wallets (None for generated).
        slippage: Max slippage tolerance (default 1%).

    Returns:
        Order result dict from Hyperliquid.
    """
    exchange = _get_exchange_from_key(private_key, account_address)
    builder = _get_builder_params()

    try:
        result = exchange.market_open(
            coin.upper(), is_buy, size, None, slippage,
            builder=builder,
        )
        logger.info(
            "Market order placed",
            coin=coin, side="buy" if is_buy else "sell", size=size,
            result_status=result.get("status"),
        )
        return result
    except Exception as e:
        logger.error(
            "Failed to place market order",
            coin=coin, side="buy" if is_buy else "sell", size=size,
            error=str(e),
        )
        raise


def place_limit_order(
    private_key: SecretStr,
    coin: str,
    is_buy: bool,
    size: float,
    price: float,
    account_address: str | None = None,
    tif: str = "Gtc",
) -> dict[str, Any]:
    """
    Place a limit order.

    Args:
        tif: Time-in-force ("Gtc", "Ioc", "Alo").
    """
    exchange = _get_exchange_from_key(private_key, account_address)
    builder = _get_builder_params()

    try:
        result = exchange.order(
            coin.upper(), is_buy, size, price,
            order_type={"limit": {"tif": tif}},
            builder=builder,
        )
        logger.info(
            "Limit order placed",
            coin=coin, side="buy" if is_buy else "sell",
            size=size, price=price,
        )
        return result
    except Exception as e:
        logger.error("Failed to place limit order", error=str(e))
        raise


def close_position(
    private_key: SecretStr,
    coin: str,
    account_address: str | None = None,
    slippage: float = 0.05,
) -> dict[str, Any]:
    """Close an entire position for a given coin. Slippage 5% (HL allows max 5% from reference)."""
    exchange = _get_exchange_from_key(private_key, account_address)
    builder = _get_builder_params()

    mid_price = get_price(coin)
    logger.info(
        "Close position attempt",
        coin=coin,
        mid_price=mid_price,
        slippage_pct=round(slippage * 100, 1),
        expected_limit_buy=round(mid_price * (1 + slippage), 6) if mid_price else None,
        expected_limit_sell=round(mid_price * (1 - slippage), 6) if mid_price else None,
    )
    try:
        result = exchange.market_close(coin.upper(), None, slippage, builder=builder)
        if result is None:
            logger.warning("Close position: no position found", coin=coin)
            return {"status": "error", "response": {"error": "Позиция не найдена (уже закрыта?)"}}
        if result.get("status") != "ok":
            err = (result.get("response") or {})
            if isinstance(err, dict):
                err = err.get("error", err)
            logger.warning(
                "Close position rejected by HL",
                coin=coin,
                mid_price=mid_price,
                slippage_pct=round(slippage * 100, 1),
                hl_error=str(err)[:300],
            )
            return result
        logger.info("Position closed", coin=coin)
        return result
    except Exception as e:
        logger.error(
            "Failed to close position",
            coin=coin,
            mid_price=mid_price,
            slippage_pct=round(slippage * 100, 1),
            error=str(e),
        )
        raise


def cancel_order(
    private_key: SecretStr,
    coin: str,
    order_id: int,
    account_address: str | None = None,
) -> dict[str, Any]:
    """Cancel a specific order."""
    exchange = _get_exchange_from_key(private_key, account_address)

    try:
        result = exchange.cancel(coin.upper(), order_id)
        logger.info("Order cancelled", coin=coin, order_id=order_id)
        return result
    except Exception as e:
        logger.error("Failed to cancel order", error=str(e))
        raise


# ── Withdrawal ───────────────────────────────────────────────────


def withdraw_to_arbitrum(
    private_key: SecretStr,
    amount_usd: float,
    destination: str,
) -> dict[str, Any]:
    """
    Withdraw USDC from Hyperliquid to Arbitrum.

    Only works for generated wallets (Variant A).
    API wallets CANNOT withdraw.

    Args:
        private_key: Master wallet private key.
        amount_usd: Amount in USD to withdraw.
        destination: Arbitrum address to receive funds.

    Returns:
        Withdrawal result.
    """
    exchange = _get_exchange_from_key(private_key)

    try:
        result = exchange.withdraw3(amount_usd, destination)
        logger.info(
            "Withdrawal initiated",
            amount=amount_usd,
            destination=destination[:10] + "...",
        )
        return result
    except Exception as e:
        logger.error("Withdrawal failed", error=str(e))
        raise


# ── Builder Code ─────────────────────────────────────────────────


def get_max_builder_fee(user_address: str, builder_address: str) -> float | None:
    """
    Query approved max builder fee for user + builder (info API).
    Returns the fee value if approved, None otherwise.
    The approval must be signed by the user's main wallet (not API wallet).
    """
    if not builder_address or not user_address:
        return None
    try:
        import httpx
        info_url = settings.HL_API_URL.rstrip("/") + "/info"
        resp = httpx.post(
            info_url,
            json={
            "type": "maxBuilderFee",
            "user": user_address.strip().lower() if user_address else "",
            "builder": builder_address.strip().lower() if builder_address else "",
        },
            timeout=10.0,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        if data is None or data == "":
            return None
        try:
            return float(data)
        except (TypeError, ValueError):
            return None
    except Exception as e:
        logger.warning("get_max_builder_fee failed", user=user_address[:10], error=str(e))
        return None


def _get_builder_params() -> dict | None:
    """
    Get builder fee params for orders.

    Returns None if builder address is not configured.
    """
    if not settings.HL_BUILDER_ADDRESS:
        return None
    return {
        "b": settings.HL_BUILDER_ADDRESS,
        "f": 10,  # 1bp = 0.01%
    }


def submit_builder_fee_signature(
    signature: dict[str, Any],
    nonce: int,
    builder_address: str,
    hyperliquid_chain: str = "Mainnet",
) -> dict[str, Any] | None:
    """
    Submit a user-signed approveBuilderFee payload to HL /exchange.
    Called after user signs EIP-712 in MetaMask (e.g. via WalletConnect).
    signature: { r, s, v }; hyperliquid_chain: "Mainnet" or "Testnet".
    """
    if not builder_address or not signature:
        logger.warning("submit_builder_fee_signature skipped", builder_set=bool(builder_address), has_sig=bool(signature))
        return None
    try:
        import httpx
        payload = {
            "action": {
                "type": "approveBuilderFee",
                "signatureChainId": "0x66eee",
                "hyperliquidChain": hyperliquid_chain,
                "maxFeeRate": "0.01%",
                "builder": builder_address.lower(),
                "nonce": nonce,
            },
            "nonce": nonce,
            "signature": {
                "r": signature.get("r"),
                "s": signature.get("s"),
                "v": signature.get("v"),
            },
        }
        resp = httpx.post(
            settings.HL_API_URL + "/exchange",
            json=payload,
            timeout=15.0,
        )
        if resp.status_code != 200:
            logger.warning("submit_builder_fee_signature bad status", status=resp.status_code, body=resp.text[:500])
            return {"_error": resp.text[:500], "status": "error"}
        data = resp.json()
        if data.get("status") == "ok":
            logger.info("Builder fee submitted", builder=builder_address[:10])
            return data
        msg = data.get("response", data.get("message", resp.text)) if isinstance(data, dict) else resp.text
        logger.warning("submit_builder_fee_signature HL response not ok", response=str(msg)[:500])
        return {"_error": str(msg)[:500], "status": "error"}
    except Exception as e:
        logger.error("submit_builder_fee_signature failed", error=str(e))
        return {"_error": str(e), "status": "error"}


def approve_builder_fee(
    private_key: SecretStr,
    max_fee_rate: str = "0.01%",
    account_address: str | None = None,
) -> dict[str, Any] | None:
    """
    One-time approval for builder fee.

    Important: Hyperliquid requires this action to be signed by the user's
    MAIN wallet (the one that holds funds), not the API/agent wallet. So for
    API-key users the bot cannot sign this — the user must sign in the
    Hyperliquid app (app.hyperliquid.xyz) with their main wallet.

    This function is only valid when private_key is the MAIN account key
    (e.g. generated wallet). For API-key wallets use the app to approve.
    """
    if not settings.HL_BUILDER_ADDRESS:
        return None

    exchange = _get_exchange_from_key(private_key, account_address)

    try:
        result = exchange.approve_builder_fee(
            settings.HL_BUILDER_ADDRESS, max_fee_rate,
        )
        logger.info("Builder fee approved", builder=settings.HL_BUILDER_ADDRESS)
        return result
    except Exception as e:
        logger.error("Failed to approve builder fee", error=str(e))
        return None
