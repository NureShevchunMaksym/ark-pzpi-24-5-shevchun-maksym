"""Резервні копії бази даних: створення, відновлення, щоденне копіювання."""

import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import models
from app.core.errors import NotFoundError
from app.db.base import utc_now
from app.services.backup_storage import storage_for

BACKUP_DIR = Path(os.getenv("BACKUP_DIR", "backups"))
DAILY_BACKUPS_KEPT = int(os.getenv("DAILY_BACKUPS_KEPT", "7"))
DAILY_INTERVAL = timedelta(days=1)
MANUAL, DAILY = "backup", "daily"
TIME_FORMAT = "%Y%m%d-%H%M%S-%f"


@dataclass(frozen=True)
class BackupInfo:
    name: str
    size: int
    created_at: datetime


class BackupService:
    def __init__(self, db: Session, directory: Path):
        self.db = db
        self.directory = directory
        self.storage = storage_for(db.get_bind())
        self.pattern = re.compile(
            rf"({MANUAL}|{DAILY})-(\d{{8}}-\d{{6}}-\d{{6}})\.{self.storage.suffix}"
        )

    def create(self, kind: str = MANUAL) -> BackupInfo:
        """Копіює базу засобами СКБД, не зупиняючи роботу сервера."""
        self.directory.mkdir(parents=True, exist_ok=True)
        name = f"{kind}-{utc_now():{TIME_FORMAT}}.{self.storage.suffix}"
        self.db.commit()
        self.storage.save(self.directory / name)
        return self._info(self.directory / name)

    def list(self) -> list[BackupInfo]:
        """Повертає копії від найновішої до найстарішої."""
        if not self.directory.is_dir():
            return []
        copies = [
            self._info(path)
            for path in self.directory.iterdir()
            if self.pattern.fullmatch(path.name)
        ]
        return sorted(copies, key=lambda copy: copy.created_at, reverse=True)

    def delete(self, name: str) -> None:
        self._path(name).unlink()

    def restore(self, name: str) -> BackupInfo:
        """Відновлює базу; повертає копію стану, що був до відновлення.

        Сеанси входу скасовуються: копія могла містити вже відкликані токени.
        """
        path = self._path(name)
        self.storage.check(path)
        previous = self.create()
        self.db.expunge_all()
        self.storage.load(path)
        self.db.execute(delete(models.AccessToken))
        self.db.commit()
        return previous

    def run_daily(self, kept: int = DAILY_BACKUPS_KEPT) -> BackupInfo | None:
        """Створює копію раз на добу й видаляє найстаріші щоденні копії."""
        copies = [copy for copy in self.list() if copy.name.startswith(DAILY)]
        if copies and utc_now() - copies[0].created_at < DAILY_INTERVAL:
            return None
        created = self.create(DAILY)
        for outdated in [created, *copies][kept:]:
            self.delete(outdated.name)
        return created

    def _path(self, name: str) -> Path:
        """Перевірка назви не дає звернутися до файлів поза текою копій."""
        path = self.directory / name
        if not self.pattern.fullmatch(name) or not path.is_file():
            raise NotFoundError("Резервна копія: запис не знайдено")
        return path

    def _info(self, path: Path) -> BackupInfo:
        moment = self.pattern.fullmatch(path.name).group(2)
        created_at = datetime.strptime(moment, TIME_FORMAT)
        return BackupInfo(
            path.name, path.stat().st_size, created_at.replace(tzinfo=timezone.utc)
        )
