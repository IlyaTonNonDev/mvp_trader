"""Subscription model — подписка на стратегию (30 дней бесплатно; платные тарифы — позже)."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import String, Integer, ForeignKey, DateTime, Boolean, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Subscription(Base):
    """
    Подписка пользователя на стратегию.

    Схема: 30 дней бесплатно. Поле subscription_type («free» / в будущем «paid»)
    заложено для платных тарифов без смены архитектуры.
    """

    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    subscriber_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    # Источник стратегии (своя или встроенная). Для старых записей может быть NULL.
    source_strategy_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("strategies.id", ondelete="SET NULL"), nullable=True, index=True,
        comment="Strategy user subscribed to (own or built-in)",
    )
    # Копия стратегии в аккаунте подписчика (или та же стратегия, если своя)
    strategy_copy_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("strategies.id", ondelete="SET NULL"), nullable=True,
        comment="Strategy copy running for subscriber (or same as source if own)",
    )

    status: Mapped[str] = mapped_column(
        String(20), default="active",
        comment="'active' | 'expired' | 'cancelled' | 'pending'",
    )
    # Тип подписки: пока только "free"; позже — "paid" и т.д.
    subscription_type: Mapped[str] = mapped_column(
        String(20), default="free",
        comment="'free' | later: 'paid', tier names",
    )

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
        comment="For 30-day free: now + 30 days",
    )
    auto_renew: Mapped[bool] = mapped_column(default=False)
    reminder_sent: Mapped[bool] = mapped_column(default=False)

    telegram_payment_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    stars_paid: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )

    subscriber: Mapped["User"] = relationship(foreign_keys=[subscriber_id])
    strategy_copy: Mapped[Optional["Strategy"]] = relationship(
        foreign_keys=[strategy_copy_id],
    )
    source_strategy: Mapped[Optional["Strategy"]] = relationship(
        foreign_keys=[source_strategy_id],
    )

    def __repr__(self) -> str:
        return (
            f"<Subscription id={self.id} subscriber={self.subscriber_id} "
            f"status={self.status} type={self.subscription_type}>"
        )
