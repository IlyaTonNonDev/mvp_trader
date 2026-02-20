"""Strategy model — parsed trading rules in JSON format."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import String, Integer, Float, ForeignKey, DateTime, Text, JSON, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Strategy(Base):
    """
    Trading strategy.

    Created when LLM parses user's natural language prompt into
    deterministic trading rules (JSON).
    """

    __tablename__ = "strategies"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    asset: Mapped[str] = mapped_column(
        String(20), nullable=False,
        comment="Trading pair, e.g. 'BTC', 'ETH'",
    )
    timeframe: Mapped[str] = mapped_column(
        String(10), nullable=False,
        comment="Candle timeframe, e.g. '1h', '4h', '1d'",
    )
    leverage: Mapped[int] = mapped_column(Integer, default=1)
    position_size_pct: Mapped[float] = mapped_column(
        Float, default=10.0,
        comment="% of free balance to use per trade",
    )

    # Parsed rules — JSON structure
    rules: Mapped[dict] = mapped_column(
        JSON, nullable=False,
        comment="Parsed entry/exit rules from LLM",
    )
    risk: Mapped[Optional[dict]] = mapped_column(
        JSON, nullable=True,
        comment="Risk management params: stop_loss, take_profit, etc.",
    )

    # Strategy state
    status: Mapped[str] = mapped_column(
        String(20), default="draft",
        comment="'draft' | 'active' | 'paused' | 'stopped'",
    )
    is_public: Mapped[bool] = mapped_column(default=False)

    # Original prompt
    original_prompt: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True,
        comment="Original natural language prompt from user",
    )

    # Marketplace / subscription copy tracking
    source_strategy_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("strategies.id", ondelete="SET NULL"), nullable=True,
        comment="Original strategy if this is a subscription copy",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(),
    )

    # Relationships
    user: Mapped["User"] = relationship(back_populates="strategies")  # noqa: F821
    trades: Mapped[list["Trade"]] = relationship(  # noqa: F821
        back_populates="strategy", lazy="noload",
    )

    def __repr__(self) -> str:
        return (
            f"<Strategy id={self.id} name='{self.name}' "
            f"asset={self.asset} tf={self.timeframe} status={self.status}>"
        )
