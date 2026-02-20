"""User model."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import BigInteger, String, Integer, Float, ForeignKey, DateTime, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class User(Base):
    """
    Platform user.

    Created on first /start interaction with the Telegram bot.
    """

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    telegram_id: Mapped[int] = mapped_column(
        BigInteger, unique=True, index=True, nullable=False,
        comment="Telegram user ID",
    )
    username: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True,
        comment="Telegram @username",
    )
    first_name: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True,
    )
    last_name: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True,
    )
    wallet_type: Mapped[str] = mapped_column(
        String(20), default="generated",
        comment="'generated' | 'api_key'",
    )
    free_prompts_remaining: Mapped[int] = mapped_column(
        Integer, default=3,
        comment="Number of free strategy prompts left",
    )
    is_active: Mapped[bool] = mapped_column(default=True)

    # ── Public profile fields ──
    bio: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True,
        comment="Public bio / description",
    )
    avatar_url: Mapped[Optional[str]] = mapped_column(
        String(500), nullable=True,
        comment="Profile avatar URL (from Telegram or custom)",
    )
    display_name: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True,
        comment="Custom display name for public profile",
    )
    is_public_profile: Mapped[bool] = mapped_column(
        default=False,
        comment="Whether profile is visible on marketplace",
    )

    # ── Event / points fields ──
    total_points: Mapped[int] = mapped_column(
        Integer, default=0,
        comment="Accumulated event points",
    )
    referral_code: Mapped[Optional[str]] = mapped_column(
        String(20), unique=True, nullable=True,
        comment="Unique referral code for this user",
    )
    referred_by_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
        comment="User who referred this user",
    )
    last_active_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
        comment="Last bot interaction (for streak tracking)",
    )

    # Risk-on: включается только в исключительные дни (сильный дневной ход)
    risk_on_enabled: Mapped[bool] = mapped_column(
        default=False,
        comment="Enable Risk-on strategy on exceptional days (parallel to normal strategies)",
    )
    risk_on_position_size_pct: Mapped[Optional[float]] = mapped_column(
        default=None,
        comment="Max position size % for Risk-on (null = use config default)",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(),
    )

    # Relationships
    wallet: Mapped["Wallet"] = relationship(  # noqa: F821
        back_populates="user", uselist=False, lazy="selectin",
    )
    strategies: Mapped[list["Strategy"]] = relationship(  # noqa: F821
        back_populates="user", lazy="noload",
    )
    trades: Mapped[list["Trade"]] = relationship(  # noqa: F821
        back_populates="user", lazy="noload",
    )

    @property
    def public_name(self) -> str:
        """Get display name for public profile."""
        if self.display_name:
            return self.display_name
        if self.first_name:
            return self.first_name
        if self.username:
            return f"@{self.username}"
        return f"Trader #{self.id}"

    @property
    def social_name(self) -> str:
        """Get name for social network: @username or TG ID."""
        if self.username:
            return f"@{self.username}"
        return f"ID:{self.telegram_id}"

    def __repr__(self) -> str:
        return (
            f"<User id={self.id} tg={self.telegram_id} "
            f"@{self.username} wallet_type={self.wallet_type}>"
        )
