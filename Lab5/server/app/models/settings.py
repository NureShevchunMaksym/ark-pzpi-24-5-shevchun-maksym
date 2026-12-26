"""Налаштування бізнес-логіки та журнал дій адміністраторів."""

from datetime import datetime

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UtcDateTime, utc_now


class SystemSetting(Base):
    """Значення, яке адміністратор задав замість початкового."""

    __tablename__ = "system_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)
    value: Mapped[float]


class RefrigeratorThreshold(Base):
    """Власні пороги холодильника; NULL означає загальне значення."""

    __tablename__ = "refrigerator_thresholds"

    id: Mapped[int] = mapped_column(primary_key=True)
    refrigerator_id: Mapped[int] = mapped_column(
        ForeignKey("refrigerators.id", ondelete="CASCADE"), unique=True
    )
    temperature_limit: Mapped[float | None]
    temperature_minutes: Mapped[float | None]
    door_minutes: Mapped[float | None]
    weight_change_g: Mapped[float | None]


class AdminAction(Base):
    __tablename__ = "admin_actions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    action: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
