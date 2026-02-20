"""
Market data API endpoints.

GET /api/market/{coin} — current price and basic info
GET /api/market/ — all prices
"""

from fastapi import APIRouter, HTTPException

from app.core import hyperliquid as hl

router = APIRouter(prefix="/api/market", tags=["market"])


@router.get("/")
async def get_all_prices():
    """Get current mid prices for all assets."""
    try:
        prices = hl.get_all_prices()
        return {"prices": prices, "count": len(prices)}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Hyperliquid API error: {str(e)}")


@router.get("/{coin}")
async def get_market_info(coin: str):
    """
    Get market info for a specific coin.

    Returns current price, 24h candle data.
    """
    coin = coin.upper()
    price = hl.get_price(coin)

    if price is None:
        raise HTTPException(status_code=404, detail=f"Coin '{coin}' not found")

    # Get last 24 candles (1h) for basic stats
    try:
        candles = hl.get_candles(coin, "1h", lookback_hours=24)

        if candles and len(candles) >= 2:
            opens = [float(c["o"]) for c in candles]
            highs = [float(c["h"]) for c in candles]
            lows = [float(c["l"]) for c in candles]
            volumes = [float(c["v"]) for c in candles]

            price_24h_ago = opens[0]
            change_24h = ((price - price_24h_ago) / price_24h_ago) * 100

            stats = {
                "high_24h": max(highs),
                "low_24h": min(lows),
                "volume_24h": sum(volumes),
                "change_24h_pct": round(change_24h, 2),
            }
        else:
            stats = {}
    except Exception:
        stats = {}

    return {
        "coin": coin,
        "price": price,
        **stats,
    }
