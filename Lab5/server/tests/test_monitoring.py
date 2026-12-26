"""Журнал подій, який сервер веде за вимірюваннями пристрою."""

import random
from datetime import datetime, timedelta, timezone

from .conftest import API

START = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(hours=6)


def reading(minute, temperature=4.0, door=False, **extra):
    data = {
        "message_id": f"m-{minute}",
        "temperature": temperature,
        "humidity": 60,
        "door_open": door,
        "recorded_at": (START + timedelta(minutes=minute)).isoformat(),
    }
    return data | extra


def send(client, fridge, readings):
    response = client.post(
        f"{API}/device/readings",
        json={"readings": readings},
        headers=fridge["device"],
    )
    assert response.status_code == 200, response.text
    return response.json()


def events(client, user, fridge, **params):
    response = client.get(f"{fridge['url']}/events", params=params, headers=user)
    return response.json()


def summary(items):
    keys = ("rule_code", "started_at", "ended_at", "value", "shelf_id")
    return sorted(tuple(str(item[key]) for key in keys) for item in items)


def test_event_is_created_and_closed(client, user, fridge):
    send(client, fridge, [reading(m, 8.5) for m in range(0, 40, 10)])
    [event] = events(client, user, fridge)
    assert (event["rule_code"], event["source"]) == ("R-01", "server")
    assert event["ended_at"] is None
    assert event["message"] == "Температура перевищила норму, найвище значення 8,5 °C"
    send(client, fridge, [reading(40)])
    [closed] = events(client, user, fridge)
    assert closed["id"] == event["id"]
    assert closed["ended_at"] is not None


def test_result_does_not_depend_on_delivery_order(client, user, fridge, make_fridge):
    """Буфер після втрати зв'язку дає той самий журнал, що й потік."""

    def scenario(shelf_id):
        result = []
        for minute in range(0, 120, 2):
            hot = 20 <= minute < 70
            weight = 900 if minute < 90 else 600
            weights = [{"shelf_id": shelf_id, "weight_g": weight}]
            result.append(
                reading(minute, 8 if hot else 4, 80 <= minute < 86, weights=weights)
            )
        return result

    def without_shelf(items):
        return [row[:-1] for row in summary(items)]

    send(client, fridge, scenario(fridge["shelf_id"]))
    expected = events(client, user, fridge)
    assert sorted(item["rule_code"] for item in expected) == ["R-01", "R-02", "R-03"]

    generator = random.Random(1)
    for number in range(3):
        other = make_fridge(f"ESP32-RND-{number}")
        shuffled = scenario(other["shelf_id"])
        generator.shuffle(shuffled)
        while shuffled:
            size = generator.randint(1, 9)
            send(client, other, shuffled[:size])
            shuffled = shuffled[size:]
        assert without_shelf(events(client, user, other)) == without_shelf(expected)


def test_late_reading_corrects_event(client, user, fridge):
    """Запізніле нормальне вимірювання розділяє хибно довгий проміжок."""
    send(client, fridge, [reading(m, 8) for m in (0, 10, 20, 30)])
    assert len(events(client, user, fridge)) == 1
    send(client, fridge, [reading(15, 4)])
    assert events(client, user, fridge) == []


def test_faulty_sensor_is_ignored(client, user, fridge):
    broken = [reading(m, 20, sensor_ok=False) for m in range(0, 60, 10)]
    send(client, fridge, broken)
    assert events(client, user, fridge) == []


def test_device_event_is_not_duplicated_by_server(client, user, fridge):
    send(client, fridge, [reading(0, door=True), reading(3, door=True), reading(5)])
    assert [e["source"] for e in events(client, user, fridge)] == ["server"]
    event = {"message_id": "e-1", "rule_code": "R-02"}
    event["started_at"] = reading(0)["recorded_at"]
    event["ended_at"] = reading(5)["recorded_at"]
    url = f"{API}/device/events"
    assert client.post(url, json=event, headers=fridge["device"]).status_code == 204
    [saved] = events(client, user, fridge)
    assert (saved["source"], saved["value"]) == ("device", 5)
    send(client, fridge, [reading(6)])
    assert len(events(client, user, fridge)) == 1


def test_own_thresholds_of_refrigerator(client, user, fridge):
    url = f"{fridge['url']}/thresholds"
    assert client.get(url, headers=user).json()["temperature_limit"] == 5
    changed = client.put(url, json={"temperature_limit": 9}, headers=user).json()
    assert (changed["temperature_limit"], changed["door_minutes"]) == (9, 2)
    send(client, fridge, [reading(m, 8) for m in range(0, 50, 10)])
    assert events(client, user, fridge) == []
    assert client.put(url, json={}, headers=user).json()["temperature_limit"] == 5
    assert client.put(url, json={"door_minutes": 0}, headers=user).status_code == 422


def test_future_reading_is_rejected(client, fridge):
    result = send(client, fridge, [reading(24 * 60)])
    assert result["rejected"][0]["reason"] == "Час вимірювання ще не настав"


def test_events_filter_and_csv(client, user, fridge):
    client.patch(
        f"{API}/users/me",
        json={"locale": "en", "units": "imperial", "timezone": "America/New_York"},
        headers=user,
    )
    hot = [reading(m, 10) for m in range(0, 40, 10)]
    send(client, fridge, [*hot, reading(40, door=True), reading(45)])
    assert len(events(client, user, fridge)) == 2
    assert len(events(client, user, fridge, rule_code="R-02")) == 1
    response = client.get(f"{fridge['url']}/events.csv", headers=user)
    assert response.content.startswith(b"\xef\xbb\xbf")
    lines = response.content.decode("utf-8-sig").splitlines()
    assert lines[0] == "Rule;Description;Started;Ended;Source"
    assert "Temperature exceeded the limit, highest value 50.0 °F" in lines[2]
