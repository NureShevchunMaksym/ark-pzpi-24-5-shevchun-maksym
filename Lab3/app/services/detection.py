"""Виявлення порушень умов зберігання за вимірюваннями (правила R-01 - R-03).

Функції модуля не звертаються до бази даних: вони отримують впорядковані
за часом вимірювання та повертають знайдені порушення.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import pairwise

from .settings import Thresholds


@dataclass(frozen=True)
class Sample:
    at: datetime
    temperature: float
    door_open: bool
    weights: dict[int, float] = field(default_factory=dict)


@dataclass(frozen=True)
class Violation:
    rule_code: str
    started_at: datetime
    ended_at: datetime | None  # None - порушення ще триває
    last_seen_at: datetime
    value: float
    shelf_id: int | None = None


@dataclass
class Period:
    """Безперервний проміжок, у якому виконується умова порушення."""

    samples: list[Sample]
    ended_at: datetime | None = None

    @property
    def started_at(self) -> datetime:
        return self.samples[0].at

    @property
    def last_seen_at(self) -> datetime:
        return self.ended_at or self.samples[-1].at

    @property
    def minutes(self) -> float:
        return (self.last_seen_at - self.started_at) / timedelta(minutes=1)


def find_periods(
    samples: Sequence[Sample],
    is_violated: Callable[[Sample], bool],
    max_gap: timedelta,
) -> list[Period]:
    """Об'єднує сусідні вимірювання з порушенням у проміжки.

    Довга перерва у вимірюваннях завершує проміжок: стан холодильника
    протягом перерви невідомий, тому не вважається порушенням.
    """
    periods: list[Period] = []
    current: Period | None = None
    previous: Sample | None = None
    for sample in samples:
        if current and previous and sample.at - previous.at > max_gap:
            current.ended_at = previous.at
            current = None
        if is_violated(sample):
            if current is None:
                current = Period([sample])
                periods.append(current)
            else:
                current.samples.append(sample)
        elif current is not None:
            current.ended_at = sample.at
            current = None
        previous = sample
    return periods


def detect(
    samples: Sequence[Sample], limits: Thresholds, max_gap: timedelta
) -> list[Violation]:
    """Застосовує правила R-01, R-02 і R-03 до впорядкованих вимірювань."""
    violations = []

    def is_hot(sample: Sample) -> bool:
        return sample.temperature > limits.temperature_limit

    for period in find_periods(samples, is_hot, max_gap):
        if period.minutes >= limits.temperature_minutes:
            highest = max(sample.temperature for sample in period.samples)
            violations.append(_from_period("R-01", period, highest))

    for period in find_periods(samples, lambda sample: sample.door_open, max_gap):
        if period.minutes > limits.door_minutes:
            violations.append(_from_period("R-02", period, period.minutes))

    for before, after in pairwise(samples):
        if before.door_open or after.door_open or after.at - before.at > max_gap:
            continue
        for shelf_id in sorted(before.weights.keys() & after.weights.keys()):
            change = after.weights[shelf_id] - before.weights[shelf_id]
            if abs(change) > limits.weight_change_g:
                violations.append(
                    Violation("R-03", before.at, after.at, after.at, change, shelf_id)
                )
    return violations


def _from_period(rule_code: str, period: Period, value: float) -> Violation:
    return Violation(
        rule_code, period.started_at, period.ended_at, period.last_seen_at, value
    )
