"""
FastAPI application entrypoint.

Runs both the REST API and the Telegram bot in the same process.
"""

from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager
from typing import Optional

import structlog
from fastapi import FastAPI, Header, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from aiogram.types import Update
from pydantic import ValidationError

from app.config import settings
from app.db.session import engine
from app.models import Base
from app.bot.bot import (
    create_bot,
    create_dispatcher,
    start_bot_polling,
    stop_bot_polling,
    start_bot_webhook,
    stop_bot_webhook,
)
from app.core.engine_worker import engine_loop, stop_engine
from app.core.subscription_worker import subscription_check_loop, stop_subscription_worker
from app.core.balance_monitor import balance_check_loop, stop_balance_monitor
from app.api.market import router as market_router
from app.api.indicators import router as indicators_router
from app.api.strategies import router as strategies_router
from app.api.backtest import router as backtest_router
from app.api.users import router as users_router
from app.api.auth import router as auth_router

logger = structlog.get_logger()

# Global bot references for clean shutdown
_bot = None
_dp = None
_bot_task = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup/shutdown lifecycle."""
    global _bot, _dp, _bot_task

    logger.info("Starting up", env=settings.APP_ENV)

    # Fail fast if encryption key is missing
    if not settings.APP_SECRET_KEY:
        raise RuntimeError(
            "APP_SECRET_KEY is not set. Generate one with: "
            "python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'"
        )

    # Create tables if they don't exist (dev convenience; use Alembic in prod)
    if settings.APP_ENV == "development":
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.info("Database tables created/verified")

    # Start Telegram bot as background task
    _bot = create_bot()
    if _bot:
        _dp = create_dispatcher()
        if settings.TELEGRAM_WEBHOOK_URL:
            if not settings.TELEGRAM_WEBHOOK_SECRET:
                raise RuntimeError(
                    "TELEGRAM_WEBHOOK_SECRET is not set. "
                    "Set a strong secret to protect webhook."
                )
            await start_bot_webhook(
                _bot,
                _dp,
                settings.TELEGRAM_WEBHOOK_URL,
                settings.TELEGRAM_WEBHOOK_SECRET,
            )
            logger.info("Telegram bot webhook configured")
        else:
            _bot_task = asyncio.create_task(start_bot_polling(_bot, _dp))
            logger.info("Telegram bot polling started as background task")
    else:
        logger.warning("Telegram bot disabled (no token)")

    # Deposit monitor disabled — бот работает только с API ключом, пополнение на app.hyperliquid.xyz

    # Start trading engine worker
    _engine_task = asyncio.create_task(engine_loop(_bot))
    logger.info("Trading engine worker started as background task")

    # Start subscription expiry checker
    _sub_task = asyncio.create_task(subscription_check_loop(_bot))
    logger.info("Subscription worker started as background task")

    # HL balance monitor — notify users when their main account balance increases
    _balance_task = asyncio.create_task(balance_check_loop(_bot))
    logger.info("Balance monitor started (HL deposit notifications)")

    yield

    # Shutdown balance monitor
    stop_balance_monitor()
    _balance_task.cancel()
    try:
        await _balance_task
    except asyncio.CancelledError:
        pass

    # Shutdown subscription worker
    stop_subscription_worker()
    _sub_task.cancel()
    try:
        await _sub_task
    except asyncio.CancelledError:
        pass

    # Shutdown trading engine
    stop_engine()
    _engine_task.cancel()
    try:
        await _engine_task
    except asyncio.CancelledError:
        pass

    # Shutdown bot
    if _bot and _dp:
        if settings.TELEGRAM_WEBHOOK_URL:
            await stop_bot_webhook(_bot)
        else:
            await stop_bot_polling(_bot, _dp)
            if _bot_task:
                _bot_task.cancel()
                try:
                    await _bot_task
                except asyncio.CancelledError:
                    pass
        logger.info("Telegram bot stopped")

    # Shutdown database
    await engine.dispose()
    logger.info("Shutting down")


app = FastAPI(
    title="HL AI Trading Bot",
    description="AI-powered trading platform on Hyperliquid via Telegram",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS for TMA — restrict in production
_cors_origins = ["*"] if settings.APP_ENV == "development" else [
    settings.TMA_URL,  # e.g. https://tma.yourdomain.com
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


# Register API routers
app.include_router(market_router)
app.include_router(indicators_router)
app.include_router(strategies_router)
app.include_router(backtest_router)
app.include_router(users_router)
app.include_router(auth_router)


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "ok"}


@app.get("/")
async def root():
    """Root endpoint."""
    return {
        "name": "HL AI Trading Bot",
        "version": "0.1.0",
        "docs": "/docs",
    }


@app.post("/telegram/webhook")
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: Optional[str] = Header(None),
):
    """Telegram webhook endpoint (protected by secret token)."""
    if not settings.TELEGRAM_WEBHOOK_SECRET:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Webhook disabled")
    if x_telegram_bot_api_secret_token != settings.TELEGRAM_WEBHOOK_SECRET:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")
    if not _bot or not _dp:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Bot not running")

    payload = await request.json()

    # Some Telegram payloads may miss message.date — fill to avoid 500s
    if isinstance(payload, dict):
        message = payload.get("message")
        if isinstance(message, dict) and message.get("date") is None:
            message["date"] = int(time.time())

    try:
        update = Update.model_validate(payload)
    except ValidationError as e:
        logger.warning("Invalid telegram update", error=str(e), payload=payload)
        return {"ok": False}

    if update.message:
        logger.info(
            "Telegram update",
            update_id=update.update_id,
            from_id=update.message.from_user.id if update.message.from_user else None,
            text=update.message.text,
        )
    else:
        logger.info("Telegram update", update_id=update.update_id, type="no_message")

    start_ts = time.monotonic()
    try:
        await _dp.feed_update(_bot, update)
    except Exception as e:
        logger.error("Telegram update handling failed", error=str(e))
        raise
    finally:
        logger.info(
            "Telegram update handled",
            ms=int((time.monotonic() - start_ts) * 1000),
            update_id=update.update_id,
        )
    return {"ok": True}
