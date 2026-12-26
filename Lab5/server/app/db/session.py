"""Підключення до бази даних та керування сеансами."""

import os
from collections.abc import Iterator

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./fridge.db")


def build_engine(url: str, **options) -> Engine:
    """Створює підключення; для SQLite вмикає перевірку зовнішніх ключів."""
    if not url.startswith("sqlite"):
        return create_engine(url, pool_pre_ping=True, **options)

    engine = create_engine(url, connect_args={"check_same_thread": False}, **options)

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    return engine


engine = build_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """Надає окремий сеанс роботи з БД для кожного запиту."""
    with SessionLocal() as session:
        yield session
