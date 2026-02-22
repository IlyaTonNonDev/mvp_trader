"""One-off: add wallets.builder_signer_address if missing. Run from backend: python scripts/add_builder_signer_address_column.py"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import text
from app.config import settings
from app.db.session import engine


async def main():
    is_sqlite = "sqlite" in settings.DATABASE_URL
    async with engine.begin() as conn:
        if is_sqlite:
            # SQLite: check then add (no IF NOT EXISTS for ADD COLUMN)
            r = await conn.execute(text("PRAGMA table_info(wallets)"))
            rows = r.fetchall()
            if any(row[1] == "builder_signer_address" for row in rows):
                print("Column builder_signer_address already exists")
                return
            await conn.execute(text("ALTER TABLE wallets ADD COLUMN builder_signer_address VARCHAR(42)"))
        else:
            await conn.execute(text(
                "ALTER TABLE wallets ADD COLUMN IF NOT EXISTS builder_signer_address VARCHAR(42)"
            ))
    print("Added wallets.builder_signer_address")


if __name__ == "__main__":
    asyncio.run(main())
