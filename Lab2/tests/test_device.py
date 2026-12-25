import pytest

from .conftest import API


def reading(message_id, **changes):
    data = {
        "message_id": message_id,
        "temperature": 4.5,
        "humidity": 61,
        "door_open": False,
        "recorded_at": "2026-12-24T10:00:00Z",
    }
    return data | changes


def send(client, fridge, *readings):
    return client.post(
        f"{API}/device/readings",
        json={"readings": list(readings)},
        headers=fridge["device"],
    )


def test_device_key_is_required(client, fridge, user):
    body = {"readings": [reading("m-1")]}
    url = f"{API}/device/readings"
    assert client.post(url, json=body).status_code == 401
    assert client.post(url, json=body, headers=user).status_code == 401
    wrong = {"X-Device-Key": "wrong"}
    assert client.post(url, json=body, headers=wrong).status_code == 401


def test_readings_are_saved_and_visible_to_owner(client, user, fridge):
    weights = [{"shelf_id": fridge["shelf_id"], "weight_g": 1030.5}]
    response = send(client, fridge, reading("m-1", weights=weights))
    assert response.json() == {"accepted": 1, "duplicates": 0, "rejected": []}
    items = client.get(f"{fridge['url']}/readings", headers=user).json()
    assert items[0]["temperature"] == 4.5
    assert items[0]["weights"] == weights
    device = client.get(f"{fridge['url']}/device", headers=user).json()
    assert device["last_seen_at"] is not None
    assert "device_key" not in device


def test_repeated_message_does_not_create_duplicate(client, user, fridge):
    send(client, fridge, reading("m-1"))
    result = send(client, fridge, reading("m-1"), reading("m-2"), reading("m-2"))
    assert result.json() == {"accepted": 1, "duplicates": 2, "rejected": []}
    assert len(client.get(f"{fridge['url']}/readings", headers=user).json()) == 2


def test_wrong_reading_does_not_block_others(client, user, fridge):
    foreign = [{"shelf_id": 999, "weight_g": 1}]
    negative = [{"shelf_id": fridge["shelf_id"], "weight_g": -1}]
    result = send(
        client,
        fridge,
        reading("hot", temperature=85),
        reading("wet", humidity=101),
        reading("foreign", weights=foreign),
        reading("negative", weights=negative),
        reading("good", temperature=-30),
    ).json()
    assert result["accepted"] == 1
    rejected = [item["message_id"] for item in result["rejected"]]
    assert rejected == ["hot", "wet", "foreign", "negative"]


def test_readings_filter_uses_absolute_time(client, user, fridge):
    send(
        client,
        fridge,
        reading("old", recorded_at="2026-12-24T11:00:00+02:00"),
        reading("new", recorded_at="2026-12-24T09:30:00Z"),
    )
    response = client.get(
        f"{fridge['url']}/readings",
        params={"since": "2026-12-24T11:15:00+02:00"},
        headers=user,
    )
    times = [item["recorded_at"] for item in response.json()]
    assert times == ["2026-12-24T09:30:00Z"]


def test_event_is_saved_once(client, user, fridge):
    event = {"message_id": "e-1", "rule_code": "R-02"}
    event["started_at"] = "2026-12-24T10:00:00Z"
    for _ in range(2):
        response = client.post(
            f"{API}/device/events", json=event, headers=fridge["device"]
        )
        assert response.status_code == 204
    events = client.get(f"{fridge['url']}/events", headers=user).json()
    assert [item["rule_code"] for item in events] == ["R-02"]


@pytest.mark.parametrize(
    "changes",
    [
        {"rule_code": "R-99"},
        {"started_at": "2026-12-24T10:00:00"},
        {"ended_at": "2026-12-24T09:00:00Z"},
    ],
)
def test_wrong_event_is_rejected(client, fridge, changes):
    event = {"message_id": "e-1", "rule_code": "R-01"}
    event |= {"started_at": "2026-12-24T10:00:00Z"} | changes
    response = client.post(f"{API}/device/events", json=event, headers=fridge["device"])
    assert response.status_code == 422


def test_refrigerator_has_only_one_device(client, user, fridge):
    data = {"serial_number": "ESP32-0002"}
    response = client.post(f"{fridge['url']}/device", json=data, headers=user)
    assert response.status_code == 409


def test_removed_device_loses_access(client, user, fridge):
    send(client, fridge, reading("m-1"))
    assert client.delete(f"{fridge['url']}/device", headers=user).status_code == 204
    assert send(client, fridge, reading("m-2")).status_code == 401
