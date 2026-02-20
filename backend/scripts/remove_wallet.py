"""One-off: remove wallet for a user by telegram_id. Usage: python scripts/remove_wallet.py 367102417"""
import asyncio
import sys
from pathlib import Path

# Add app to path when run as script
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.db.session import async_session_factory
from app.models.user import User
from app.models.wallet import Wallet


async def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/remove_wallet.py <telegram_id>")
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
            print(f"User {telegram_id} has no wallet already")
            return
        wallet = user.wallet
        await session.delete(wallet)
        await session.commit()
        print(f"Wallet removed for user telegram_id={telegram_id} (wallet id={wallet.id}, address={wallet.address[:10]}...)")


if __name__ == "__main__":
    asyncio.run(main())
