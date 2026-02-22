"""
Очистка сетапа кошелька: удаление записей из wallets и сброс users.wallet_type.
После запуска можно заново пройти подключение API ключа в боте.

Варианты:
  python scripts/clear_wallet_setup.py           — очистить все кошельки (вся таблица wallets)
  python scripts/clear_wallet_setup.py 367102417 — очистить только кошелёк пользователя с этим telegram_id
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select, delete
from sqlalchemy.orm import selectinload

from app.db.session import async_session_factory
from app.models.user import User
from app.models.wallet import Wallet


async def main():
    telegram_id = int(sys.argv[1]) if len(sys.argv) > 1 else None

    async with async_session_factory() as session:
        if telegram_id is not None:
            result = await session.execute(
                select(User).where(User.telegram_id == telegram_id).options(selectinload(User.wallet))
            )
            user = result.scalar_one_or_none()
            if not user:
                print(f"User telegram_id={telegram_id} not found")
                sys.exit(1)
            if user.wallet:
                await session.delete(user.wallet)
                user.wallet_type = "generated"
                await session.commit()
                print(f"Wallet cleared for telegram_id={telegram_id}. Можно заново пройти сетап в боте.")
            else:
                print(f"User {telegram_id} has no wallet.")
        else:
            deleted = await session.execute(delete(Wallet))
            count = deleted.rowcount
            result = await session.execute(select(User))
            users = result.scalars().all()
            for u in users:
                u.wallet_type = "generated"
            await session.commit()
            print(f"Удалено кошельков: {count}. Сброшен wallet_type у {len(users)} пользователей. Можно заново пройти сетап в боте.")


if __name__ == "__main__":
    asyncio.run(main())
