"""
Builder fee approval via web page: one link from bot, user connects wallet in browser and signs.
No WalletConnect, no QR.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import structlog

from app.config import settings
from app.db.session import get_db
from app.models import User, Wallet
from app.core.hyperliquid import submit_builder_fee_signature
from app.utils.builder_fee_token import verify_hl_approve_token

router = APIRouter(prefix="/hl-approve", tags=["builder-fee"])
logger = structlog.get_logger()

_STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


class SubmitBody(BaseModel):
    p: str
    s: str
    address: str
    signature: dict
    nonce: int


@router.get("", response_class=HTMLResponse)
async def hl_approve_page(p: Optional[str] = None, s: Optional[str] = None):
    """Serve the builder fee signing page. Requires valid ?p=...&s=... from bot."""
    payload = verify_hl_approve_token(p, s)
    if not payload:
        from fastapi.responses import JSONResponse
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": "Неверная или устаревшая ссылка. Запустите «Выдать разрешение» в боте снова."},
            media_type="application/json; charset=utf-8",
        )
    if not settings.HL_BUILDER_ADDRESS:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Builder fee отключён.")
    html_path = _STATIC_DIR / "hl_approve.html"
    if not html_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Page not found")
    html = html_path.read_text(encoding="utf-8")
    config = {
        "builder": settings.HL_BUILDER_ADDRESS,
        "chainId": 421614,
        "hyperliquidChain": "Testnet" if settings.USE_TESTNET else "Mainnet",
        "submitUrl": "/hl-approve/submit",
    }
    html = html.replace("__CONFIG_JSON__", json.dumps(config))
    return HTMLResponse(html)


@router.post("/submit")
async def hl_approve_submit(body: SubmitBody, db: AsyncSession = Depends(get_db)):
    """Accept signature from the page and submit to Hyperliquid."""
    payload = verify_hl_approve_token(body.p, body.s)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Неверная или устаревшая ссылка.",
        )
    telegram_id, wallet_id = payload
    result = await db.execute(select(User).where(User.telegram_id == telegram_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    wallet = (await db.execute(select(Wallet).where(Wallet.id == wallet_id))).scalar_one_or_none()
    if not wallet or wallet.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Wallet not found")
    sig = body.signature
    if not isinstance(sig.get("r"), str) or not isinstance(sig.get("s"), str) or sig.get("v") is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid signature format")
    hyperliquid_chain = "Testnet" if settings.USE_TESTNET else "Mainnet"
    builder_addr = (settings.HL_BUILDER_ADDRESS or "").strip()
    logger.info("hl_approve_submit calling HL", builder_len=len(builder_addr), has_sig=bool(sig))
    out = submit_builder_fee_signature(
        signature=sig,
        nonce=body.nonce,
        builder_address=settings.HL_BUILDER_ADDRESS,
        hyperliquid_chain=hyperliquid_chain,
    )
    if not out:
        logger.warning("hl_approve_submit HL returned None", builder_len=len(builder_addr))
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Не удалось отправить подпись в Hyperliquid. Попробуйте снова.",
        )
    if out.get("status") == "error":
        err = out.get("_error", "Unknown error") or "Unknown error"
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Hyperliquid: {err}",
        )
    wallet.builder_approved = True
    wallet.builder_signer_address = body.address
    await db.commit()
    return {"status": "ok"}
