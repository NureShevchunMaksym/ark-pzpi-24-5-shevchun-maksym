"""Копіювання бази даних засобами конкретної СКБД."""

import os
import re
import sqlite3
import subprocess
from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from sqlalchemy import Engine

from app.core.errors import ConflictError, UnavailableError
from app.db.base import Base

COPY_LINE = re.compile(r"COPY public\.(\w+) \((.+)\) FROM stdin;")
LOCK_TIMEOUT = "-c lock_timeout=10s"


class BackupStorage(ABC):
    """Спільний інтерфейс: зберегти базу у файл, перевірити й завантажити."""

    suffix: str

    def __init__(self, engine: Engine):
        self.engine = engine

    @abstractmethod
    def save(self, path: Path) -> None: ...

    @abstractmethod
    def columns(self, path: Path) -> dict[str, set[str]]:
        """Читає всю копію та повертає стовпці її таблиць."""

    @abstractmethod
    def load(self, path: Path) -> None: ...

    def check(self, path: Path) -> None:
        """Пошкоджена або несумісна копія не повинна замінити робочу базу."""
        expected = {
            table.name: set(table.columns.keys())
            for table in Base.metadata.sorted_tables
        }
        found = self.columns(path)
        if any(found.get(name) != columns for name, columns in expected.items()):
            raise ConflictError("Резервна копія пошкоджена або має іншу структуру")


class SqliteStorage(BackupStorage):
    suffix = "db"

    def save(self, path: Path) -> None:
        with self._live_connection() as live, closing(sqlite3.connect(path)) as copy:
            live.backup(copy)

    def columns(self, path: Path) -> dict[str, set[str]]:
        result = {}
        with self._open(path) as copy:
            try:
                if copy.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                    return {}
                for table in Base.metadata.sorted_tables:
                    rows = copy.execute(f"PRAGMA table_info({table.name})")
                    result[table.name] = {row[1] for row in rows}
            except sqlite3.DatabaseError:
                return {}
        return result

    def load(self, path: Path) -> None:
        with self._open(path) as copy, self._live_connection() as live:
            copy.backup(live)

    @staticmethod
    def _open(path: Path):
        uri = f"{path.resolve().as_uri()}?mode=ro"
        return closing(sqlite3.connect(uri, uri=True))

    @contextmanager
    def _live_connection(self) -> Iterator[sqlite3.Connection]:
        connection = self.engine.raw_connection()
        try:
            yield connection.driver_connection
        finally:
            connection.close()


class PostgresStorage(BackupStorage):
    """Використовує pg_dump і pg_restore; їхню теку задає змінна PG_BIN."""

    suffix = "dump"

    def save(self, path: Path) -> None:
        # Під час збою не повинен лишитися неповний файл із назвою копії.
        partial = path.with_suffix(".partial")
        try:
            self._run("pg_dump", "--format=custom", "--no-owner", f"--file={partial}")
            partial.replace(path)
        except subprocess.CalledProcessError as error:
            raise UnavailableError("Не вдалося створити резервну копію") from error
        finally:
            partial.unlink(missing_ok=True)

    def columns(self, path: Path) -> dict[str, set[str]]:
        try:
            script = self._run(
                "pg_restore", "--data-only", "--file=-", str(path), connect=False
            )
        except subprocess.CalledProcessError:
            return {}
        result = {}
        for line in script.splitlines():
            if match := COPY_LINE.fullmatch(line):
                table, names = match.groups()
                result[table] = {name.strip('"') for name in names.split(", ")}
        return result

    def load(self, path: Path) -> None:
        """Замінює всі дані однією транзакцією: за помилки база не зміниться."""
        try:
            self._run(
                "pg_restore",
                "--clean",
                "--if-exists",
                "--no-owner",
                "--single-transaction",
                "--exit-on-error",
                f"--dbname={self.engine.url.database}",
                str(path),
            )
        except subprocess.CalledProcessError as error:
            raise ConflictError("Не вдалося відновити резервну копію") from error
        self.engine.dispose()  # старі підключення пам'ятають видалені таблиці

    def _run(self, program: str, *arguments: str, connect: bool = True) -> str:
        """Пароль передається через середовище: аргументи видно іншим процесам."""
        url = self.engine.url
        environment = os.environ | {"PGCLIENTENCODING": "UTF8"}
        if connect:
            environment |= {
                "PGHOST": url.host or "localhost",
                "PGPORT": str(url.port or 5432),
                "PGUSER": url.username or "",
                "PGPASSWORD": url.password or "",
                "PGDATABASE": url.database or "",
                "PGOPTIONS": LOCK_TIMEOUT,
            }
        command = Path(os.getenv("PG_BIN", "")) / program
        try:
            result = subprocess.run(
                [str(command), *arguments],
                env=environment,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                check=True,
            )
        except FileNotFoundError as error:
            raise UnavailableError(f"Програму {program} не знайдено") from error
        return result.stdout


STORAGES = {"sqlite": SqliteStorage, "postgresql": PostgresStorage}


def storage_for(engine: Engine) -> BackupStorage:
    return STORAGES[engine.dialect.name](engine)
