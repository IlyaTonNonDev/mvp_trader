"""Trade model — records of executed trades."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import String, Float, ForeignKey, DateTime, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Trade(Base):
    """
    Executed trade record.

    Each trade is linked to a User and a Strategy.
    """

    __tablename__ = "trades"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    strategy_id: Mapped[int] = mapped_column(
        ForeignKey("strategies.id", ondelete="SET NULL"), nullable=True, index=True,
    )
    asset: Mapped[str] = mapped_column(String(20), nullable=False)
    side: Mapped[str] = mapped_column(
        String(10), nullable=False,
        comment="'long' | 'short'",
    )
    action: Mapped[str] = mapped_column(
        String(10), nullable=False,
        comment="'open' | 'close'",
    )
    size: Mapped[float] = mapped_column(Float, nullable=False, comment="Position size in asset units")
    entry_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    exit_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    pnl: Mapped[Optional[float]] = mapped_column(Float, nullable=True, comment="Realized P&L in USD")
    pnl_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True, comment="Realized P&L in %")
    leverage: Mapped[int] = mapped_column(default=1)

    # Hyperliquid order info
    hl_order_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    hl_status: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True,
        comment="Order status from Hyperliquid",
    )
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )

    # Relationships
    user: Mapped["User"] = relationship(back_populates="trades")  # noqa: F821
    strategy: Mapped[Optional["Strategy"]] = relationship(back_populates="trades")  # noqa: F821

    def __repr__(self) -> str:
        return (
            f"<Trade id={self.id} {self.side} {self.action} "
            f"{self.asset} sz={self.size} pnl={self.pnl}>"
        )
