"""Правила R-01 - R-03 без бази даних."""

from datetime import datetime, timedelta, timezone

import pytest

from app.services.detection import Sample, detect
from app.services.settings import Thresholds

START = datetime(2026, 12, 20, 10, tzinfo=timezone.utc)
LIMITS = Thresholds(5, 30, 2, 50)
GAP = timedelta(minutes=15)


def at(minute):
    return START + timedelta(minutes=minute)


def sample(minute, temperature=4.0, door=False, **weights):
    shelves = {int(name[1:]): value for name, value in weights.items()}
    return Sample(at(minute), temperature, door, shelves)


def rules(*samples):
    return [item.rule_code for item in detect(samples, LIMITS, GAP)]


@pytest.mark.parametrize(("duration", "expected"), [(29, []), (30, ["R-01"])])
def test_temperature_needs_half_an_hour(duration, expected):
    samples = [sample(0, 7), sample(14, 9), sample(28, 6), sample(duration, 7)]
    assert rules(*samples) == expected


def test_temperature_equal_to_limit_is_normal():
    assert rules(*(sample(minute, 5.0) for minute in range(0, 60, 10))) == []


def test_finished_and_ongoing_periods():
    hot = [sample(minute, 6 + minute / 10) for minute in range(0, 40, 10)]
    [ongoing] = detect(hot, LIMITS, GAP)
    assert (ongoing.started_at, ongoing.ended_at) == (START, None)
    assert ongoing.value == 9
    [finished] = detect([*hot, sample(40)], LIMITS, GAP)
    assert finished.ended_at == at(40)


def test_long_gap_does_not_count_as_violation():
    """Між 10-ю та 40-ю хвилинами стан холодильника невідомий."""
    assert rules(sample(0, 8), sample(10, 8), sample(40, 8), sample(50, 8)) == []


@pytest.mark.parametrize(("duration", "expected"), [(2, []), (3, ["R-02"])])
def test_door_must_be_open_longer_than_two_minutes(duration, expected):
    assert rules(sample(0, door=True), sample(duration)) == expected


def test_weight_change_with_closed_door():
    [event] = detect([sample(0, s1=900, s2=100), sample(1, s1=700, s2=90)], LIMITS, GAP)
    assert (event.rule_code, event.shelf_id, event.value) == ("R-03", 1, -200)


def test_weight_change_with_open_door_is_expected():
    samples = [sample(0, s1=900), sample(1, door=True, s1=700), sample(2, s1=700)]
    assert rules(*samples) == []


def test_weight_change_equal_to_limit_is_noise():
    assert rules(sample(0, s1=900), sample(1, s1=850)) == []


def test_no_samples():
    assert rules() == []
