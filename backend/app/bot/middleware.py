"""
Bot middleware — injects database session into handlers.

Every handler receives `session: AsyncSession` as a keyword argument.
"""

from typing import Callable, Any, Awaitable

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from app.db.session import async_session_factory


class DbSessionMiddleware(BaseMiddleware):
    """Middleware that provides an async DB session to each handler."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        async with async_session_factory() as session:
            data["session"] = session
            try:
                result = await handler(event, data)
                await session.commit()
                return result
            except Exception:
                await session.rollback()
                raise
