"""Довідник категорій, правил зберігання та продуктів."""

from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name_uk: Mapped[str] = mapped_column(String(100), unique=True)
    name_en: Mapped[str] = mapped_column(String(100), unique=True)

    rules: Mapped[list["StorageRule"]] = relationship(
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="StorageRule.id",
    )


class StorageRule(Base):
    __tablename__ = "storage_rules"
    __table_args__ = (
        UniqueConstraint("category_id", "package_state", name="uq_rules_state"),
        CheckConstraint("package_state IN ('sealed', 'opened')", name="ck_rules_state"),
        CheckConstraint("min_temperature <= max_temperature", name="ck_rules_range"),
        CheckConstraint("shelf_life_days > 0", name="ck_rules_shelf_life"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id", ondelete="CASCADE")
    )
    package_state: Mapped[str] = mapped_column(String(10))
    min_temperature: Mapped[Decimal] = mapped_column(Numeric(4, 1))
    max_temperature: Mapped[Decimal] = mapped_column(Numeric(4, 1))
    shelf_life_days: Mapped[int]


class Ingredient(Base):
    """Узагальнений інгредієнт: пов'язує продукти різних виробників із рецептами."""

    __tablename__ = "ingredients"

    id: Mapped[int] = mapped_column(primary_key=True)
    name_uk: Mapped[str] = mapped_column(String(100), unique=True)
    name_en: Mapped[str] = mapped_column(String(100), unique=True)


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("unit IN ('g', 'ml', 'pcs')", name="ck_products_unit"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"), index=True
    )
    ingredient_id: Mapped[int | None] = mapped_column(
        ForeignKey("ingredients.id", ondelete="SET NULL"), index=True
    )
    name: Mapped[str] = mapped_column(String(200), index=True)
    barcode: Mapped[str | None] = mapped_column(String(14), unique=True)
    unit: Mapped[str] = mapped_column(String(3))

    category: Mapped[Category] = relationship()
    ingredient: Mapped[Ingredient | None] = relationship()
