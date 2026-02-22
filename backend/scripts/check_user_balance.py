"""Check why balance might be 0 for a user. Usage: python scripts/check_user_balance.py <telegram_id>"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.db.session import async_session_factory
from app.models.user import User
from app.core.hyperliquid import get_balance, get_user_state
from app.config import settings
import httpx


async def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/check_user_balance.py <telegram_id>")
        sys.exit(1)
    telegram_id = int(sys.argv[1])
    async with async_session_factory() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == telegram_id).options(selectinload(User.wallet))
        )
        user = result.scalar_one_or_none()
        if not user:
            print(f"User telegram_id={telegram_id} not found")
            sys.exit(1)
        if not user.wallet:
            print(f"User {telegram_id} has no wallet")
            sys.exit(1)
    addr = user.wallet.address
    addr_lower = addr.lower() if addr else ""
    print(f"Telegram ID: {telegram_id}")
    print(f"Wallet type: {user.wallet.wallet_type}")
    print(f"Address (used for balance): {addr}")
    print()

    # Via our get_balance (uses SDK -> clearinghouseState)
    balance = get_balance(addr)
    print("get_balance() result:", balance)
    if balance.get("free_balance", 0) == 0 and balance.get("account_value", 0) == 0:
        balance_lower = get_balance(addr_lower)
        print("get_balance(addr.lower()) result:", balance_lower)
    print()

    # Raw clearinghouseState (Perps) — HL often expects lowercase
    info_url = settings.HL_API_URL.rstrip("/") + "/info"
    r_perp = httpx.post(
        info_url,
        json={"type": "clearinghouseState", "user": addr_lower},
        timeout=10.0,
    )
    print("HL clearinghouseState (Perps) status:", r_perp.status_code)
    if r_perp.status_code == 200:
        data = r_perp.json()
        ms = data.get("marginSummary", {})
        print("  marginSummary.accountValue:", ms.get("accountValue"))
        print("  marginSummary.totalMarginUsed:", ms.get("totalMarginUsed"))
        print("  withdrawable:", data.get("withdrawable"))
    else:
        print("  body:", r_perp.text[:300])
    print()

    # Raw spotClearinghouseState (Spot)
    r_spot = httpx.post(
        info_url,
        json={"type": "spotClearinghouseState", "user": addr_lower},
        timeout=10.0,
    )
    print("HL spotClearinghouseState (Spot) status:", r_spot.status_code)
    if r_spot.status_code == 200:
        data = r_spot.json()
        balances = data.get("balances", [])
        for b in balances[:5]:
            if b.get("total") and float(b.get("total", 0) or 0) > 0:
                print(f"  {b.get('coin')}: total={b.get('total')}")
    else:
        print("  body:", r_spot.text[:300])

    print()
    print("Conclusion: Trading uses Perps balance (clearinghouseState).")
    print("If accountValue is 0 but you have USDC in Spot, move funds via Perps <> Spot in HL app.")


if __name__ == "__main__":
    asyncio.run(main())
