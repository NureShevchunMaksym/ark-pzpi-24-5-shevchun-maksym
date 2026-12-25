"""Базовий клас моделей і типи стовпців."""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import BigInteger, DateTime, Numeric
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.types import TypeDecorator


class Base(DeclarativeBase):
    """Базовий клас ORM-моделей."""


class UtcDateTime(TypeDecorator):
    """Момент часу, який завжди зберігається та повертається в UTC."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Час має містити часовий пояс")
        return value.astimezone(timezone.utc)

    def process_result_value(self, value: datetime | None, dialect):
        if value is None:
            return None
        if value.tzinfo is None:  # SQLite не зберігає часовий пояс
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class ExactQuantity(TypeDecorator):
    """Кількість із точністю до тисячних.

    SQLite зберігає NUMERIC як число з рухомою комою, через що залишок
    після списання може не дорівнювати нулю. Тому в SQLite зберігається
    ціла кількість тисячних часток, а в інших СКБД - NUMERIC(10, 3).
    """

    impl = Numeric(10, 3)
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "sqlite":
            return dialect.type_descriptor(BigInteger())
        return dialect.type_descriptor(Numeric(10, 3))

    def process_bind_param(self, value: Decimal | int | None, dialect):
        if value is None or dialect.name != "sqlite":
            return value
        return int(Decimal(value) * 1000)

    def process_result_value(self, value, dialect):
        if value is None or dialect.name != "sqlite":
            return value
        return Decimal(value) / 1000


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
