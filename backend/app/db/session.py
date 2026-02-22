"""Async database session management."""

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import settings

# Create async engine (SQLite for local dev, Postgres for prod)
_is_sqlite = "sqlite" in settings.DATABASE_URL
_engine_kw = {
    "echo": settings.APP_ENV == "development",
}
if _is_sqlite:
    _engine_kw["connect_args"] = {"check_same_thread": False}
else:
    _engine_kw["pool_size"] = 20
    _engine_kw["max_overflow"] = 10
    _engine_kw["pool_pre_ping"] = True

engine = create_async_engine(settings.DATABASE_URL, **_engine_kw)

# Session factory
async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncSession:
    """FastAPI dependency — yields an async database session."""
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
