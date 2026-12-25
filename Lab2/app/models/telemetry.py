"""Вимірювання та події, отримані від пристрою."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UtcDateTime, utc_now


class Reading(Base):
    __tablename__ = "readings"
    __table_args__ = (
        UniqueConstraint("device_id", "message_id", name="uq_readings_message"),
        CheckConstraint(
            "temperature BETWEEN -30 AND 50", name="ck_readings_temperature"
        ),
        CheckConstraint("humidity BETWEEN 0 AND 100", name="ck_readings_humidity"),
        Index("ix_readings_device_time", "device_id", "recorded_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"))
    message_id: Mapped[str] = mapped_column(String(36))
    temperature: Mapped[Decimal] = mapped_column(Numeric(4, 1))
    humidity: Mapped[Decimal] = mapped_column(Numeric(4, 1))
    door_open: Mapped[bool]
    sensor_ok: Mapped[bool] = mapped_column(default=True)
    recorded_at: Mapped[datetime] = mapped_column(UtcDateTime)
    received_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)

    weights: Mapped[list["WeightReading"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True
    )


class WeightReading(Base):
    __tablename__ = "weight_readings"
    __table_args__ = (
        UniqueConstraint("reading_id", "shelf_id", name="uq_weights_shelf"),
        CheckConstraint("weight_g >= 0", name="ck_weights_value"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    reading_id: Mapped[int] = mapped_column(
        ForeignKey("readings.id", ondelete="CASCADE")
    )
    shelf_id: Mapped[int] = mapped_column(
        ForeignKey("shelves.id", ondelete="CASCADE"), index=True
    )
    weight_g: Mapped[Decimal] = mapped_column(Numeric(8, 1))


class StorageEvent(Base):
    __tablename__ = "storage_events"
    __table_args__ = (
        UniqueConstraint("device_id", "message_id", name="uq_events_message"),
        CheckConstraint(
            "rule_code IN ('R-01', 'R-02', 'R-03', 'R-04')", name="ck_events_rule"
        ),
        CheckConstraint(
            "ended_at IS NULL OR ended_at >= started_at", name="ck_events_period"
        ),
        Index("ix_events_device_time", "device_id", "started_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"))
    message_id: Mapped[str] = mapped_column(String(36))
    rule_code: Mapped[str] = mapped_column(String(4))
    started_at: Mapped[datetime] = mapped_column(UtcDateTime)
    ended_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    received_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
