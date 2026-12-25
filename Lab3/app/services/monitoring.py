"""Ведення журналу подій холодильника за даними пристрою."""

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import models
from app.repositories import TelemetryRepository

from .detection import Sample, Violation, detect
from .settings import SettingsService


class EventMonitor:
    """Узгоджує журнал подій із вимірюваннями пристрою.

    Після втрати зв'язку вимірювання надходять із запізненням і не за
    порядком, тому змінена частина журналу щоразу обчислюється заново.
    Результат не залежить від порядку надходження пакетів.
    """

    def __init__(self, db: Session, device: models.Device):
        self.db = db
        self.device = device
        settings = SettingsService(db)
        self.limits = settings.thresholds(device.refrigerator_id)
        self.max_gap = timedelta(minutes=settings.load().max_gap_minutes)

    def refresh(self, since: datetime) -> None:
        """Оновлює події, на які могли вплинути дані від моменту since."""
        start = self._last_calm_moment(since)
        found = {
            self._key(violation): violation
            for violation in detect(self._samples(start), self.limits, self.max_gap)
            if not self._reported_by_device(violation)
        }
        for event in self._server_events(start):
            violation = found.pop(event.message_id, None)
            if violation is None:
                self.db.delete(event)
            else:
                event.ended_at = violation.ended_at
                event.value = round(violation.value, 1)
        repository = TelemetryRepository(self.db)
        for key, violation in found.items():
            repository.add_once(
                models.StorageEvent(
                    refrigerator_id=self.device.refrigerator_id,
                    device_id=self.device.id,
                    message_id=key,
                    source="server",
                    rule_code=violation.rule_code,
                    shelf_id=violation.shelf_id,
                    started_at=violation.started_at,
                    ended_at=violation.ended_at,
                    value=round(violation.value, 1),
                )
            )

    def _last_calm_moment(self, since: datetime) -> datetime | None:
        """Останнє вимірювання без порушень: раніше нього журнал не зміниться."""
        reading = models.Reading
        return self.db.scalar(
            select(reading.recorded_at)
            .where(
                reading.device_id == self.device.id,
                reading.recorded_at < since,
                reading.sensor_ok,
                reading.door_open.is_(False),
                reading.temperature <= self.limits.temperature_limit,
            )
            .order_by(reading.recorded_at.desc())
            .limit(1)
        )

    def _samples(self, start: datetime | None) -> list[Sample]:
        reading = models.Reading
        query = select(reading).where(
            reading.device_id == self.device.id, reading.sensor_ok
        )
        if start is not None:
            query = query.where(reading.recorded_at >= start)
        query = query.options(selectinload(reading.weights)).order_by(
            reading.recorded_at, reading.message_id
        )
        return [
            Sample(
                at=row.recorded_at,
                temperature=float(row.temperature),
                door_open=row.door_open,
                weights={item.shelf_id: float(item.weight_g) for item in row.weights},
            )
            for row in self.db.scalars(query)
        ]

    def _server_events(self, start: datetime | None) -> list[models.StorageEvent]:
        event = models.StorageEvent
        query = select(event).where(
            event.device_id == self.device.id, event.source == "server"
        )
        if start is not None:
            query = query.where(event.started_at >= start)
        return list(self.db.scalars(query))

    def _reported_by_device(self, violation: Violation) -> bool:
        """Пристрій уже повідомив про це порушення, другий запис не потрібен."""
        event = models.StorageEvent
        return any(
            (item.ended_at or item.started_at) >= violation.started_at - self.max_gap
            for item in self.db.scalars(
                select(event).where(
                    event.device_id == self.device.id,
                    event.source == "device",
                    event.rule_code == violation.rule_code,
                    event.shelf_id.is_(None) | (event.shelf_id == violation.shelf_id),
                    event.started_at <= violation.last_seen_at,
                )
            )
        )

    @staticmethod
    def _key(violation: Violation) -> str:
        """Сталий ключ події: повторний розрахунок не створює дублікатів."""
        moment = int(violation.started_at.timestamp())
        return f"srv:{violation.rule_code}:{violation.shelf_id or 0}:{moment}"
