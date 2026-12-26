"""Математичні функції пріоритету та їх застосування до партій."""

from datetime import datetime, timedelta, timezone

import pytest

from app.core.i18n import Localizer
from app.services.priority import (
    Factor,
    degree_hours,
    expiry_severity,
    level_of,
    merge_periods,
    total_score,
)
from app.services.settings import SystemSettings

from .conftest import API

NOW = datetime.now(timezone.utc).replace(microsecond=0)
GAP = timedelta(minutes=15)


@pytest.mark.parametrize(
    ("days", "level"),
    [(-1, "expired"), (0, "today"), (1, "soon"), (2, "soon"), (3, "week")]
    + [(7, "week"), (8, "normal"), (30, "normal")],
)
def test_expiry_alone_gives_level_from_its_name(days, level):
    settings = SystemSettings()
    score = settings.weight_expiry * expiry_severity(days)
    assert level_of(score, days, settings) == level


def test_expiry_severity_never_increases_with_days():
    values = [expiry_severity(days) for days in range(-3, 20)]
    assert values == sorted(values, reverse=True)


def test_degree_hours_uses_trapezoids():
    points = [(NOW + timedelta(minutes=10 * i), t) for i, t in enumerate([5, 8, 8, 5])]
    # (3/2 + 3 + 3/2) °C · 1/6 год = 1
    assert degree_hours(points, 5, GAP) == pytest.approx(1)
    assert degree_hours(points, 8, GAP) == 0
    assert degree_hours(points, 5, timedelta(minutes=5)) == 0


def test_periods_are_merged():
    a, b, c, d = (NOW + timedelta(hours=i) for i in range(4))
    assert merge_periods([(b, c), (a, b), (a, c)]) == [(a, c)]
    assert merge_periods([(c, d), (a, b)]) == [(a, b), (c, d)]


def test_score_is_limited():
    factors = [Factor("R-04", 50, 2), Factor("R-01", 30, 2)]
    assert total_score(factors) == 100
    assert total_score([]) == 0


@pytest.fixture
def add_batch(client, user, fridge):
    def add(days, **changes):
        today = Localizer("uk", "Europe/Kyiv", "metric").today()
        data = {"product_id": fridge["product_id"], "quantity": 500}
        data["expires_on"] = str(today + timedelta(days=days))
        response = client.post(
            f"{fridge['url']}/batches", json=data | changes, headers=user
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]

    return add


def priorities(client, user, fridge):
    return client.get(f"{fridge['url']}/priorities", headers=user).json()


def test_batches_are_ordered_by_priority(client, user, fridge, add_batch):
    week, today, expired = add_batch(5), add_batch(0), add_batch(-1)
    items = priorities(client, user, fridge)
    ids = [item["batch_id"] for item in items]
    assert ids == [expired, today, week, fridge["batch_id"]]
    assert [item["level"] for item in items] == ["expired", "today", "week", "normal"]
    assert items[1]["score"] == 60
    assert items[1]["message"] == "Використати сьогодні"


def test_heat_raises_priority_of_exposed_batch_only(client, user, fridge, add_batch):
    exposed = add_batch(3, added_at=(NOW - timedelta(days=1)).isoformat())
    fresh = add_batch(3)
    readings = [
        {
            "message_id": f"m-{i}",
            "temperature": 16,
            "humidity": 50,
            "door_open": False,
            "recorded_at": (NOW - timedelta(hours=3, minutes=-10 * i)).isoformat(),
        }
        for i in range(7)
    ]
    body = {"readings": readings}
    client.post(f"{API}/device/readings", json=body, headers=fridge["device"])
    items = {item["batch_id"]: item for item in priorities(client, user, fridge)}
    # Молочні продукти: межа 6 °C, перевищення 10 °C протягом години = 10 °C·год.
    [_, heat] = items[exposed]["factors"]
    assert (heat["rule_code"], heat["severity"], heat["points"]) == ("R-01", 1, 30)
    assert items[exposed]["score"] == items[fresh]["score"] + 30
    assert items[exposed]["level"] == "today"


def test_weight_change_affects_only_its_shelf(client, user, fridge, add_batch):
    on_shelf = add_batch(3, shelf_id=fridge["shelf_id"])
    elsewhere = add_batch(3)
    event = {"message_id": "e-1", "rule_code": "R-03", "value": -250}
    event |= {"shelf_id": fridge["shelf_id"], "started_at": utc_soon()}
    response = client.post(f"{API}/device/events", json=event, headers=fridge["device"])
    assert response.status_code == 204
    items = {item["batch_id"]: item for item in priorities(client, user, fridge)}
    assert items[on_shelf]["score"] == items[elsewhere]["score"] + 5


def utc_soon():
    return datetime.now(timezone.utc).isoformat()


def test_changed_weights_change_score(client, user, admin, fridge, add_batch):
    batch = add_batch(0)
    url = f"{API}/admin/settings"
    assert client.patch(url, json={"weight_expiry": 20}, headers=admin).is_success
    item = next(
        item for item in priorities(client, user, fridge) if item["batch_id"] == batch
    )
    assert (item["score"], item["level"]) == (24, "week")


def test_empty_refrigerator(client, user, make_fridge):
    fridge = make_fridge("ESP32-EMPTY")
    assert priorities(client, user, fridge) == []


def test_statistics(client, user, fridge):
    url = f"{API}/batches/{fridge['batch_id']}/consumptions"
    client.post(url, json={"quantity": 600}, headers=user)
    client.post(url, json={"quantity": 200, "kind": "discarded"}, headers=user)
    readings = [
        {
            "message_id": f"m-{i}",
            "temperature": value,
            "humidity": 50,
            "door_open": False,
            "recorded_at": (NOW - timedelta(minutes=60 - minute)).isoformat(),
        }
        for i, (minute, value) in enumerate([(0, 4), (10, 4), (12, 10)])
    ]
    body = {"readings": readings}
    client.post(f"{API}/device/readings", json=body, headers=fridge["device"])
    data = client.get(f"{fridge['url']}/statistics", headers=user).json()
    assert (data["used_batches"], data["discarded_batches"]) == (0.6, 0.2)
    assert data["waste_percent"] == 25
    # (4·10 + 7·2) / 12 = 4,5, тоді як звичайне середнє дорівнює 6
    assert data["temperature"]["average"] == 4.5
    assert data["events"] == {"R-01": 0, "R-02": 0, "R-03": 0, "R-04": 0}


def test_statistics_without_data(client, user, make_fridge):
    fridge = make_fridge("ESP32-EMPTY")
    data = client.get(f"{fridge['url']}/statistics", headers=user).json()
    assert (data["temperature"], data["waste_percent"]) == (None, None)
