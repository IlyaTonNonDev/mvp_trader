"""
Тестовый ордер ~$10 для проверки подключения к Hyperliquid.

Открывает LONG по указанному активу (по умолчанию BTC). Позицию закрываете вручную на HL.

Запуск на сервере (из корня проекта /opt/trading-bot):

  # Если скрипт уже в образе (после деплоя с пересборкой backend):
  docker compose -f docker-compose.prod.yml run --rm backend python scripts/test_trade_10usd.py <telegram_id> [COIN] [SIZE_USD]

  # Если образа ещё нет — подмонтировать scripts с хоста:
  docker compose -f docker-compose.prod.yml run --rm -v $(pwd)/backend/scripts:/app/scripts backend python scripts/test_trade_10usd.py <telegram_id> [COIN] [SIZE_USD]

Примеры:
  docker compose -f docker-compose.prod.yml run --rm backend python scripts/test_trade_10usd.py 367102417
  docker compose -f docker-compose.prod.yml run --rm backend python scripts/test_trade_10usd.py 367102417 BTC 10
  docker compose -f docker-compose.prod.yml run --rm backend python scripts/test_trade_10usd.py 367102417 ETH 15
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
from app.core import hyperliquid as hl


async def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/test_trade_10usd.py <telegram_id> [COIN] [SIZE_USD]")
        print("Example: python scripts/test_trade_10usd.py 367102417 BTC 10")
        sys.exit(1)

    telegram_id = int(sys.argv[1])
    coin = (sys.argv[2] if len(sys.argv) > 2 else "BTC").upper()
    try:
        size_usd = float(sys.argv[3]) if len(sys.argv) > 3 else 10.0
    except ValueError:
        size_usd = 10.0

    if size_usd < 5:
        print("SIZE_USD must be >= 5")
        sys.exit(1)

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
        address = wallet.address
        account_address = address if wallet.wallet_type == "api_key" else None

        balance_info = hl.get_balance(address)
        free = balance_info.get("free_balance", 0.0)
        if free < size_usd:
            print(f"Low balance: ${free:.2f}. Need >= ${size_usd:.2f}")
            sys.exit(1)

        price = hl.get_price(coin)
        if not price or price <= 0:
            print(f"Cannot get price for {coin}")
            sys.exit(1)

        size_asset = size_usd / price
        sz_decimals = hl.get_sz_decimals(coin)
        size_asset = round(size_asset, sz_decimals)
        if size_asset <= 0:
            print("Size rounded to zero")
            sys.exit(1)

        print(f"Opening LONG {coin}: size {size_asset} (~${size_usd:.2f}) at ~{price}")
        pk = decrypt_private_key(wallet.encrypted_key)

        try:
            order_result = hl.place_market_order(
                private_key=pk,
                coin=coin,
                is_buy=True,
                size=size_asset,
                account_address=account_address,
            )
        except Exception as e:
            print(f"Order failed: {e}")
            sys.exit(1)

        filled, err = hl.parse_order_result(order_result)
        if filled:
            print("OK. Position opened. Close it manually on Hyperliquid.")
        else:
            print(f"Order rejected: {err or 'unknown'}")
            sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
