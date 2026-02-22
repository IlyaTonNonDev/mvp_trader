"""
Signed token for one-time builder fee approval link.
Bot generates (p, s); GET/POST /hl-approve verify (p, s) and decode telegram_id, wallet_id.
"""

from __future__ import annotations

import base64
import hmac
import json
import time
from typing import Tuple

from app.config import settings


def _hmac(key: str, payload: str) -> str:
    raw = key.encode("utf-8")
    if len(raw) < 32:
        raw = (raw * 4)[:32]
    return hmac.new(raw, payload.encode("utf-8"), "sha256").hexdigest()


def build_hl_approve_token(telegram_id: int, wallet_id: int, ttl_sec: int = 1800) -> Tuple[str, str] | None:
    """Build (p, s) for link. p = base64 payload, s = HMAC. Returns None if APP_SECRET_KEY empty."""
    if not settings.APP_SECRET_KEY:
        return None
    exp = int(time.time()) + ttl_sec
    payload = json.dumps({"tg": telegram_id, "w": wallet_id, "exp": exp})
    p = base64.urlsafe_b64encode(payload.encode("utf-8")).decode("utf-8").rstrip("=")
    s = _hmac(settings.APP_SECRET_KEY, p)
    return (p, s)


def verify_hl_approve_token(p: str | None, s: str | None) -> Tuple[int, int] | None:
    """Verify (p, s) and return (telegram_id, wallet_id) or None."""
    if not p or not s or not settings.APP_SECRET_KEY:
        return None
    p_for_hmac = p  # HMAC was computed over p without padding (build uses .rstrip("="))
    try:
        pad = 4 - (len(p) % 4)
        if pad != 4:
            p = p + ("=" * pad)
        raw = base64.urlsafe_b64decode(p)
        data = json.loads(raw.decode("utf-8"))
    except Exception:
        return None
    if _hmac(settings.APP_SECRET_KEY, p_for_hmac) != s:
        return None
    exp = data.get("exp")
    if not exp or int(exp) < int(time.time()):
        return None
    tg = data.get("tg")
    w = data.get("w")
    if tg is None or w is None:
        return None
    return (int(tg), int(w))
