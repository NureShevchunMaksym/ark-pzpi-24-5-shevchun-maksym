"""Резервні копії бази даних SQLite."""

import os
import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import models
from app.core.errors import ConflictError, NotFoundError, UnavailableError
from app.db.base import Base, utc_now

BACKUP_DIR = Path(os.getenv("BACKUP_DIR", "backups"))
NAME_PATTERN = re.compile(r"backup-\d{8}-\d{6}-\d{6}\.db")


@dataclass(frozen=True)
class BackupInfo:
    name: str
    size: int
    created_at: datetime


class BackupService:
    def __init__(self, db: Session, directory: Path):
        self.db = db
        self.directory = directory
        if db.get_bind().dialect.name != "sqlite":
            raise UnavailableError("Для цієї СКБД використовуйте її власні засоби")

    def create(self) -> BackupInfo:
        """Копіює базу засобами SQLite, не зупиняючи роботу сервера."""
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / f"backup-{utc_now():%Y%m%d-%H%M%S-%f}.db"
        self.db.commit()
        with self._live_connection() as live, closing(sqlite3.connect(path)) as copy:
            live.backup(copy)
        return self._info(path)

    def list(self) -> list[BackupInfo]:
        if not self.directory.is_dir():
            return []
        paths = [
            path
            for path in self.directory.iterdir()
            if NAME_PATTERN.fullmatch(path.name)
        ]
        return [self._info(path) for path in sorted(paths, reverse=True)]

    def delete(self, name: str) -> None:
        self._path(name).unlink()

    def restore(self, name: str) -> BackupInfo:
        """Відновлює базу; повертає копію стану, що був до відновлення.

        Сеанси входу скасовуються: копія могла містити вже відкликані токени.
        """
        path = self._path(name)
        with closing(
            sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        ) as copy:
            self._check(copy)
            previous = self.create()
            self.db.expunge_all()
            with self._live_connection() as live:
                copy.backup(live)
        self.db.execute(delete(models.AccessToken))
        self.db.commit()
        return previous

    def _path(self, name: str) -> Path:
        """Перевірка назви не дає звернутися до файлів поза текою копій."""
        path = self.directory / name
        if not NAME_PATTERN.fullmatch(name) or not path.is_file():
            raise NotFoundError("Резервна копія: запис не знайдено")
        return path

    @contextmanager
    def _live_connection(self) -> Iterator[sqlite3.Connection]:
        connection = self.db.get_bind().raw_connection()
        try:
            yield connection.driver_connection
        finally:
            connection.close()

    @staticmethod
    def _check(copy: sqlite3.Connection) -> None:
        """Пошкоджена або несумісна копія не повинна замінити робочу базу."""
        try:
            is_valid = copy.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            for table in Base.metadata.sorted_tables:
                rows = copy.execute(f"PRAGMA table_info({table.name})")
                is_valid &= {row[1] for row in rows} == set(table.columns.keys())
        except sqlite3.DatabaseError:
            is_valid = False
        if not is_valid:
            raise ConflictError("Резервна копія пошкоджена або має іншу структуру")

    @staticmethod
    def _info(path: Path) -> BackupInfo:
        moment = datetime.strptime(path.stem, "backup-%Y%m%d-%H%M%S-%f")
        return BackupInfo(
            path.name, path.stat().st_size, moment.replace(tzinfo=timezone.utc)
        )
