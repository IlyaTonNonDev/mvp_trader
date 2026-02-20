"""
Однократное одобрение builder fee для кошелька пользователя.

Без этого HL отклоняет ордера с ошибкой "Builder fee has not been approved".
Запустить один раз на сервере для своего telegram_id.

Запуск (из корня проекта /opt/trading-bot):

  docker compose -f docker-compose.prod.yml run --rm -v $(pwd)/backend/scripts:/app/scripts backend python scripts/approve_builder_fee.py <telegram_id>

Пример:
  docker compose -f docker-compose.prod.yml run --rm -v $(pwd)/backend/scripts:/app/scripts backend python scripts/approve_builder_fee.py 367102417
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
from app.core.hyperliquid import approve_builder_fee
from app.config import settings


async def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/approve_builder_fee.py <telegram_id>")
        sys.exit(1)

    telegram_id = int(sys.argv[1])

    if not settings.HL_BUILDER_ADDRESS:
        print("HL_BUILDER_ADDRESS is not set. Builder fee approval is not needed.")
        sys.exit(0)

    async with async_session_factory() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == telegram_id).options(selectinload(User.wallet))
        )
        user = result.scalar_one_or_none()
        if not user:
            print(f"User telegram_id={telegram_id} not found")
            sys.exit(1)
        if not user.wallet:
            print("No wallet. Connect API key in the bot first.")
            sys.exit(1)

        wallet = user.wallet
        account_address = wallet.address if wallet.wallet_type == "api_key" else None
        pk = decrypt_private_key(wallet.encrypted_key)

        out = approve_builder_fee(pk, account_address=account_address)
        if out is not None:
            print("Builder fee approved. You can place orders now.")
        else:
            print("Approval failed or builder not configured. Check logs.")
            sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
