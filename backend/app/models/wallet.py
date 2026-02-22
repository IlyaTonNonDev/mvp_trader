"""Wallet model — stores encrypted private keys / API secrets."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import String, Boolean, Float, ForeignKey, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Wallet(Base):
    """
    User wallet.

    Stores either a generated Ethereum private key (encrypted with Fernet)
    or a Hyperliquid API wallet secret (also encrypted).

    SECURITY:
    - encrypted_key is NEVER logged or printed.
    - __repr__ and __str__ hide the encrypted_key field.
    """

    __tablename__ = "wallets"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False,
    )
    wallet_type: Mapped[str] = mapped_column(
        String(20), nullable=False,
        comment="'generated' | 'api_key'",
    )
    address: Mapped[str] = mapped_column(
        String(42), nullable=False,
        comment="Public Ethereum address (not secret)",
    )
    encrypted_key: Mapped[str] = mapped_column(
        String(512), nullable=False,
        comment="Fernet-encrypted private key or API secret",
    )
    builder_approved: Mapped[bool] = mapped_column(
        Boolean, default=False,
        comment="Whether builder fee was approved (set after WC sign)",
    )
    builder_signer_address: Mapped[Optional[str]] = mapped_column(
        String(42), nullable=True,
        comment="Address that signed builder fee (wallet user connects to HL); we only learn it after WC sign",
    )
    last_balance_usd: Mapped[Optional[float]] = mapped_column(
        Float, nullable=True,
        comment="Last known HL account value (for deposit notification)",
    )
    last_balance_checked_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
        comment="When last_balance_usd was updated",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )

    # Relationships
    user: Mapped["User"] = relationship(back_populates="wallet")  # noqa: F821

    def __repr__(self) -> str:
        # SECURITY: Never expose encrypted_key in repr
        addr_short = f"{self.address[:6]}...{self.address[-4:]}" if self.address else "N/A"
        return (
            f"<Wallet id={self.id} user_id={self.user_id} "
            f"type={self.wallet_type} addr={addr_short}>"
        )

    def __str__(self) -> str:
        return self.__repr__()
