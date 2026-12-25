"""Показники роботи холодильника за період."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import pairwise

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models

from .priority import Point, degree_hours
from .settings import SettingsService


@dataclass(frozen=True)
class TemperatureSummary:
    minimum: float
    maximum: float
    average: float | None  # None - немає двох сусідніх вимірювань
    excess_degree_hours: float


@dataclass(frozen=True)
class Statistics:
    since: datetime
    until: datetime
    temperature: TemperatureSummary | None
    events: dict[str, int]
    used_batches: float
    discarded_batches: float
    waste_percent: float | None


def weighted_average(points: Sequence[Point], max_gap: timedelta) -> float | None:
    """Середнє, зважене за часом: часті вимірювання не мають переваги."""
    area = seconds = 0.0
    for (start, first), (end, second) in pairwise(points):
        if end - start <= max_gap:
            duration = (end - start).total_seconds()
            area += (first + second) / 2 * duration
            seconds += duration
    return area / seconds if seconds else None


class StatisticsService:
    def __init__(self, db: Session, refrigerator_id: int):
        self.db = db
        self.refrigerator_id = refrigerator_id

    def calculate(self, since: datetime, until: datetime) -> Statistics:
        used, discarded = self._consumption(since, until)
        total = used + discarded
        return Statistics(
            since=since,
            until=until,
            temperature=self._temperature(since, until),
            events=self._events(since, until),
            used_batches=round(used, 2),
            discarded_batches=round(discarded, 2),
            waste_percent=round(100 * discarded / total, 1) if total else None,
        )

    def _temperature(
        self, since: datetime, until: datetime
    ) -> TemperatureSummary | None:
        reading = models.Reading
        rows = self.db.execute(
            select(reading.recorded_at, reading.temperature)
            .join(models.Device, models.Device.id == reading.device_id)
            .where(
                models.Device.refrigerator_id == self.refrigerator_id,
                reading.sensor_ok,
                reading.recorded_at.between(since, until),
            )
            .order_by(reading.recorded_at)
        )
        points = [(at, float(temperature)) for at, temperature in rows]
        if not points:
            return None
        settings = SettingsService(self.db)
        limit = settings.thresholds(self.refrigerator_id).temperature_limit
        max_gap = timedelta(minutes=settings.load().max_gap_minutes)
        average = weighted_average(points, max_gap)
        return TemperatureSummary(
            minimum=min(value for _, value in points),
            maximum=max(value for _, value in points),
            average=None if average is None else round(average, 1),
            excess_degree_hours=round(degree_hours(points, limit, max_gap), 2),
        )

    def _events(self, since: datetime, until: datetime) -> dict[str, int]:
        event = models.StorageEvent
        rows = self.db.execute(
            select(event.rule_code, func.count())
            .where(
                event.refrigerator_id == self.refrigerator_id,
                event.started_at.between(since, until),
            )
            .group_by(event.rule_code)
        )
        counts = dict.fromkeys(("R-01", "R-02", "R-03", "R-04"), 0)
        return counts | {code: count for code, count in rows}

    def _consumption(self, since: datetime, until: datetime) -> tuple[float, float]:
        """Частки партій: грами, мілілітри й штуки не можна додавати напряму."""
        rows = self.db.execute(
            select(
                models.Consumption.kind,
                models.Consumption.quantity,
                models.Batch.quantity_initial,
            )
            .join(models.Batch, models.Batch.id == models.Consumption.batch_id)
            .where(
                models.Batch.refrigerator_id == self.refrigerator_id,
                models.Consumption.created_at.between(since, until),
            )
        )
        shares = {"used": 0.0, "discarded": 0.0}
        for kind, quantity, initial in rows:
            shares[kind] += float(quantity / initial)
        return shares["used"], shares["discarded"]
