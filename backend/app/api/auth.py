"""
TMA Authentication — validates Telegram initData via HMAC.

POST /api/auth/tma — validate initData, return user info
"""

from __future__ import annotations

import hashlib
import hmac
import json
from urllib.parse import unquote, parse_qs
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.config import settings
from app.db.session import async_session_factory
from app.models.user import User

from sqlalchemy import select

router = APIRouter(prefix="/api/auth", tags=["auth"])


class TMAAuthRequest(BaseModel):
    init_data: str


class TMAAuthResponse(BaseModel):
    user_id: int
    telegram_id: int
    username: Optional[str] = None
    first_name: Optional[str] = None


def validate_init_data(init_data: str, bot_token: str) -> Optional[dict]:
    """
    Validate Telegram Mini App initData using HMAC-SHA256.

    See: https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app

    Returns parsed user data if valid, None otherwise.
    """
    try:
        parsed = parse_qs(init_data)

        # Extract hash
        received_hash = parsed.get("hash", [None])[0]
        if not received_hash:
            return None

        # Build data-check-string (sorted, excluding hash)
        pairs = []
        for part in init_data.split("&"):
            key = part.split("=")[0]
            if key != "hash":
                pairs.append(part)
        pairs.sort()
        data_check_string = "\n".join(pairs)

        # HMAC validation
        secret_key = hmac.new(
            b"WebAppData", bot_token.encode(), hashlib.sha256
        ).digest()
        calculated_hash = hmac.new(
            secret_key, data_check_string.encode(), hashlib.sha256
        ).hexdigest()

        if calculated_hash != received_hash:
            return None

        # Parse user JSON
        user_json = parsed.get("user", [None])[0]
        if not user_json:
            return None

        return json.loads(unquote(user_json))

    except Exception:
        return None


@router.post("/tma", response_model=TMAAuthResponse)
async def auth_tma(req: TMAAuthRequest):
    """
    Authenticate a TMA user via initData.

    In development mode, accepts any initData and returns user_id=1.
    In production, validates HMAC signature.
    """
    # Development mode bypass — ONLY for local testing, never in production
    if settings.APP_ENV == "development" and not settings.TELEGRAM_BOT_TOKEN:
        import structlog
        structlog.get_logger().warning("DEV AUTH BYPASS — not for production!")
        async with async_session_factory() as session:
            result = await session.execute(select(User).limit(1))
            user = result.scalar_one_or_none()
            if user:
                return TMAAuthResponse(
                    user_id=user.id,
                    telegram_id=user.telegram_id,
                    username=user.username,
                    first_name=user.first_name,
                )

    # Production: validate initData
    bot_token = settings.TELEGRAM_BOT_TOKEN
    if not bot_token:
        raise HTTPException(status_code=500, detail="Bot token not configured")

    user_data = validate_init_data(req.init_data, bot_token)
    if not user_data:
        raise HTTPException(status_code=401, detail="Invalid initData")

    telegram_id = user_data.get("id")
    if not telegram_id:
        raise HTTPException(status_code=401, detail="No user ID in initData")

    # Find user in DB
    async with async_session_factory() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == telegram_id)
        )
        user = result.scalar_one_or_none()

        if not user:
            raise HTTPException(status_code=404, detail="User not found. Start the bot first.")

        return TMAAuthResponse(
            user_id=user.id,
            telegram_id=user.telegram_id,
            username=user.username,
            first_name=user.first_name,
        )
