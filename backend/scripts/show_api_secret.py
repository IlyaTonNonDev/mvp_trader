"""
One-off: show API Secret for a user by telegram_id (for self-recovery, e.g. import to MetaMask).

SECURITY: Run only on a trusted server. The key is printed to stdout — copy it and clear the terminal.
Usage: python scripts/show_api_secret.py <telegram_id>

Example: python scripts/show_api_secret.py 367102417
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.db.session import async_session_factory
from app.models.user import User
from app.models.wallet import Wallet
from app.core.wallet_manager import decrypt_private_key


async def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/show_api_secret.py <telegram_id>")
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
            print(f"User {telegram_id} has no wallet")
            sys.exit(1)
        wallet = user.wallet
        try:
            secret = decrypt_private_key(wallet.encrypted_key)
            raw = secret.get_secret_value()
        except Exception as e:
            print(f"Decrypt failed: {e}")
            sys.exit(1)
        print("\n" + "!" * 60)
        print("API SECRET (private key) — copy and delete this output. Do not share.")
        print("!" * 60)
        print(raw)
        print("!" * 60 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
