"""Партії продуктів та облік використання."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, ExactQuantity, UtcDateTime, utc_now

from .catalog import Product
from .refrigerator import Refrigerator


class Batch(Base):
    __tablename__ = "batches"
    __table_args__ = (
        CheckConstraint("quantity_initial > 0", name="ck_batches_initial"),
        CheckConstraint(
            "quantity_left >= 0 AND quantity_left <= quantity_initial",
            name="ck_batches_left",
        ),
        CheckConstraint(
            "status IN ('active', 'used', 'discarded', 'expired')",
            name="ck_batches_status",
        ),
        Index("ix_batches_fridge_expiry", "refrigerator_id", "status", "expires_on"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    refrigerator_id: Mapped[int] = mapped_column(
        ForeignKey("refrigerators.id", ondelete="CASCADE")
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), index=True
    )
    shelf_id: Mapped[int | None] = mapped_column(
        ForeignKey("shelves.id", ondelete="SET NULL"), index=True
    )
    quantity_initial: Mapped[Decimal] = mapped_column(ExactQuantity)
    quantity_left: Mapped[Decimal] = mapped_column(ExactQuantity)
    expires_on: Mapped[date]
    opened_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    status: Mapped[str] = mapped_column(String(10), default="active")
    added_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)

    product: Mapped[Product] = relationship()
    refrigerator: Mapped[Refrigerator] = relationship()


class BatchStatusChange(Base):
    """Журнал життєвого циклу партії: хто або що змінило її стан."""

    __tablename__ = "batch_status_changes"
    __table_args__ = (
        CheckConstraint("source IN ('user', 'server')", name="ck_changes_source"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(
        ForeignKey("batches.id", ondelete="CASCADE"), index=True
    )
    old_status: Mapped[str] = mapped_column(String(10))
    new_status: Mapped[str] = mapped_column(String(10))
    source: Mapped[str] = mapped_column(String(10))
    changed_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)


class Consumption(Base):
    __tablename__ = "consumptions"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_consumptions_quantity"),
        CheckConstraint("kind IN ('used', 'discarded')", name="ck_consumptions_kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(
        ForeignKey("batches.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    quantity: Mapped[Decimal] = mapped_column(ExactQuantity)
    kind: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
