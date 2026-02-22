"""Print wallet setup for a user by telegram_id (no secrets). Usage: python scripts/show_wallet_setup.py 367102417"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.db.session import async_session_factory
from app.models.user import User


async def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/show_wallet_setup.py <telegram_id>")
        sys.exit(1)
    telegram_id = int(sys.argv[1])
    async with async_session_factory() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == telegram_id).options(selectinload(User.wallet))
        )
        user = result.scalar_one_or_none()
        if not user:
            print(f"User with telegram_id={telegram_id} not found")
            sys.exit(1)
        if not user.wallet:
            print(f"User {telegram_id} has no wallet. Need to connect API key / create wallet first.")
            return
        w = user.wallet
        lines = [
            f"Telegram ID: {telegram_id}",
            f"Username: @{user.username or '—'}",
            f"Wallet type: {w.wallet_type}",
            f"Address (HL / API): {w.address}",
            f"Builder fee approved: {w.builder_approved}",
            f"Builder signer address: {w.builder_signer_address or '—'}",
        ]
        print("\n".join(lines))


if __name__ == "__main__":
    asyncio.run(main())
