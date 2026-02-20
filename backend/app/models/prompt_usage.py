"""PromptUsage model — tracks free/paid strategy prompt usage."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import String, Integer, Boolean, ForeignKey, DateTime, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class PromptUsage(Base):
    """
    Tracks each strategy prompt usage (free or paid).

    Every call to LLM for strategy parsing is recorded here.
    """

    __tablename__ = "prompt_usages"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    strategy_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("strategies.id", ondelete="SET NULL"), nullable=True,
        comment="NULL if parsing failed",
    )
    is_free: Mapped[bool] = mapped_column(
        Boolean, nullable=False,
        comment="True if a free prompt was used",
    )
    telegram_payment_id: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True,
        comment="Telegram payment charge ID (null if free)",
    )
    stars_amount: Mapped[int] = mapped_column(
        Integer, default=0,
        comment="0 for free, 50 for paid",
    )
    prompt_text: Mapped[str] = mapped_column(
        Text, nullable=False,
        comment="Original prompt text from user",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )

    def __repr__(self) -> str:
        return (
            f"<PromptUsage id={self.id} user_id={self.user_id} "
            f"free={self.is_free} stars={self.stars_amount}>"
        )
