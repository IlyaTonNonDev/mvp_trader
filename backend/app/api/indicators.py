"""
Indicators API endpoint.

GET /api/indicators/{coin}?timeframe=1h — all indicator values for a coin.
"""

from fastapi import APIRouter, HTTPException, Query

from app.core.indicators import get_coin_indicators

router = APIRouter(prefix="/api/indicators", tags=["indicators"])


@router.get("/{coin}")
async def get_indicators(
    coin: str,
    timeframe: str = Query(default="1h", pattern="^(1m|5m|15m|30m|1h|4h|1d)$"),
):
    """
    Get all technical indicators for a coin.

    Supported timeframes: 1m, 5m, 15m, 30m, 1h, 4h, 1d.
    """
    try:
        result = get_coin_indicators(coin, timeframe)
        if result["price"] is None:
            raise HTTPException(status_code=404, detail=f"Coin '{coin.upper()}' not found")
        return result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Error computing indicators: {str(e)}")
