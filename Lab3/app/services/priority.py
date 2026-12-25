"""Пріоритет використання продуктів: P = min(100; Σ w·s).

w - вага правила, s - серйозність порушення. Серйозність безрозмірна:
0 - порушення немає, 1 - типове порушення, 2 - найбільше значення.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import pairwise

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.core.i18n import Localizer
from app.db.base import utc_now
from app.repositories import BatchRepository

from .lifecycle import effective_expiry, storage_rule
from .settings import SettingsService, SystemSettings

MAX_PRIORITY = 100
MAX_SEVERITY = 2.0

EXPIRY_HORIZON_DAYS = 7  # пізніша дата ще не впливає на пріоритет
EXPIRY_LAST_DAY = 1.2  # серйозність в останній день придатності
EXPIRY_HALF_DAYS = 3  # за стільки днів до строку серйозність удвічі менша

EXPOSURE_NORM = 10.0  # градусо-години, що відповідають серйозності 1
DOOR_NORM_MINUTES = 30.0
WEIGHT_NORM_G = 500.0
RECENT = timedelta(hours=24)  # двері та вага впливають лише протягом доби

Period = tuple[datetime, datetime]
Point = tuple[datetime, float]


@dataclass(frozen=True)
class Factor:
    """Внесок одного правила в пріоритет."""

    rule_code: str
    weight: float
    severity: float

    @property
    def points(self) -> float:
        return self.weight * self.severity


@dataclass(frozen=True)
class Priority:
    batch: models.Batch
    expires_on: date
    days_left: int
    score: float
    level: str
    message: str
    factors: list[Factor]


def expiry_severity(days_left: int) -> float:
    """Зростає гіперболічно з наближенням дати придатності."""
    if days_left < 0:
        return MAX_SEVERITY
    if days_left > EXPIRY_HORIZON_DAYS:
        return 0.0
    return EXPIRY_LAST_DAY * EXPIRY_HALF_DAYS / (EXPIRY_HALF_DAYS + days_left)


def degree_hours(points: Sequence[Point], limit: float, max_gap: timedelta) -> float:
    """Інтеграл перевищення температури за часом (метод трапецій), °C·год."""
    total = 0.0
    for (start, first), (end, second) in pairwise(points):
        if end - start > max_gap:
            continue
        excess = (max(0.0, first - limit) + max(0.0, second - limit)) / 2
        total += excess * ((end - start) / timedelta(hours=1))
    return total


def merge_periods(periods: Sequence[Period]) -> list[Period]:
    """Об'єднує перетини, щоб не враховувати один час двічі."""
    merged: list[Period] = []
    for start, end in sorted(periods):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def total_score(factors: Sequence[Factor]) -> float:
    return round(min(MAX_PRIORITY, sum(factor.points for factor in factors)), 1)


def level_of(score: float, days_left: int, settings: SystemSettings) -> str:
    if days_left < 0:
        return "expired"
    if score >= settings.level_today:
        return "today"
    if score >= settings.level_soon:
        return "soon"
    if score >= settings.level_week:
        return "week"
    return "normal"


class PriorityService:
    """Обчислює пріоритети всіх партій одного холодильника."""

    def __init__(self, db: Session, refrigerator: models.Refrigerator):
        self.db = db
        self.refrigerator = refrigerator
        service = SettingsService(db)
        self.settings = service.load()
        self.max_gap = timedelta(minutes=self.settings.max_gap_minutes)
        self.limit = service.thresholds(refrigerator.id).temperature_limit

    def evaluate(self, now: datetime | None = None) -> list[Priority]:
        """Повертає партії від найвищого пріоритету до найнижчого."""
        now = now or utc_now()
        batches = BatchRepository(self.db).list_in_stock(self.refrigerator.id)
        if not batches:
            return []
        events = self._events(min(batch.added_at for batch in batches), now)
        warm = self._warm_periods(events, now)
        result = [self._evaluate(batch, events, warm, now) for batch in batches]
        return sorted(result, key=lambda item: (-item.score, item.expires_on))

    def _evaluate(
        self,
        batch: models.Batch,
        events: list[models.StorageEvent],
        warm: list[list[Point]],
        now: datetime,
    ) -> Priority:
        localizer = Localizer.for_user(self.refrigerator.owner)
        expires_on = effective_expiry(batch)
        days_left = (expires_on - localizer.today(now)).days
        recent = [
            event
            for event in events
            if event.started_at >= max(now - RECENT, batch.added_at)
        ]
        settings = self.settings
        severities = [
            ("R-04", settings.weight_expiry, expiry_severity(days_left)),
            ("R-01", settings.weight_temperature, self._heat(batch, warm)),
            ("R-02", settings.weight_door, self._door(recent)),
            ("R-03", settings.weight_shelf, self._shelf(recent, batch.shelf_id)),
        ]
        factors = [Factor(*item) for item in severities if item[2] > 0]
        score = total_score(factors)
        level = level_of(score, days_left, settings)
        message = localizer.text(level, date=localizer.date(expires_on))
        return Priority(batch, expires_on, days_left, score, level, message, factors)

    def _heat(self, batch: models.Batch, warm: list[list[Point]]) -> float:
        """Накопичене перевищення температури за весь час зберігання партії."""
        rule = storage_rule(batch.product, opened=batch.opened_at is not None)
        limit = self.limit if rule is None else float(rule.max_temperature)
        exposure = sum(
            degree_hours(
                [point for point in points if point[0] >= batch.added_at],
                limit,
                self.max_gap,
            )
            for points in warm
        )
        return min(MAX_SEVERITY, exposure / EXPOSURE_NORM)

    @staticmethod
    def _door(recent: list[models.StorageEvent]) -> float:
        minutes = sum(
            float(event.value or 0) for event in recent if event.rule_code == "R-02"
        )
        return min(1.0, minutes / DOOR_NORM_MINUTES)

    @staticmethod
    def _shelf(recent: list[models.StorageEvent], shelf_id: int | None) -> float:
        changes = [
            abs(float(event.value or 0))
            for event in recent
            if event.rule_code == "R-03" and event.shelf_id == shelf_id
        ]
        if shelf_id is None or not changes:
            return 0.0
        return min(1.0, max(changes) / WEIGHT_NORM_G)

    def _events(self, since: datetime, now: datetime) -> list[models.StorageEvent]:
        event = models.StorageEvent
        query = select(event).where(
            event.refrigerator_id == self.refrigerator.id,
            event.rule_code != "R-04",
            event.started_at <= now,
            event.ended_at.is_(None) | (event.ended_at >= since),
        )
        return list(self.db.scalars(query))

    def _warm_periods(
        self, events: list[models.StorageEvent], now: datetime
    ) -> list[list[Point]]:
        """Температура протягом подій R-01."""
        periods = merge_periods(
            [
                (event.started_at, event.ended_at or now)
                for event in events
                if event.rule_code == "R-01"
            ]
        )
        reading = models.Reading
        result = []
        for start, end in periods:
            rows = self.db.execute(
                select(reading.recorded_at, reading.temperature)
                .join(models.Device, models.Device.id == reading.device_id)
                .where(
                    models.Device.refrigerator_id == self.refrigerator.id,
                    reading.sensor_ok,
                    reading.recorded_at.between(start, end),
                )
                .order_by(reading.recorded_at)
            )
            result.append([(at, float(temperature)) for at, temperature in rows])
        return result
