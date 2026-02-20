"""
Strategy API endpoints.

POST /api/strategies/parse — parse natural language to strategy JSON
"""

from fastapi import APIRouter, HTTPException

from app.schemas.strategy import StrategyParseRequest, StrategyParseResponse
from app.core.strategy_parser import parse_strategy

router = APIRouter(prefix="/api/strategies", tags=["strategies"])


@router.post("/parse", response_model=StrategyParseResponse)
async def parse_strategy_endpoint(request: StrategyParseRequest):
    """
    Parse a natural language strategy description into structured trading rules.

    Requires ANTHROPIC_API_KEY to be configured.
    """
    try:
        result = parse_strategy(request.prompt)
        return result
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Parsing error: {str(e)}")
