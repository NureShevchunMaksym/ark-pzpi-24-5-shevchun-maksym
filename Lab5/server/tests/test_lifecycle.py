"""Життєвий цикл партії та правило R-04."""

from datetime import date, datetime, timedelta, timezone

import pytest

from app import models
from app.core.i18n import Localizer
from app.services.lifecycle import ExpiryService

from .conftest import API, EXPIRES_ON


def get_batch(client, user, fridge):
    return client.get(f"{API}/batches/{fridge['batch_id']}", headers=user).json()


def history(client, user, fridge):
    url = f"{API}/batches/{fridge['batch_id']}/history"
    items = client.get(url, headers=user).json()
    return [(item["old_status"], item["new_status"], item["source"]) for item in items]


def moment(day: date, hour: int) -> datetime:
    return datetime(day.year, day.month, day.day, hour, tzinfo=timezone.utc)


def test_batch_expires_after_last_day_in_user_timezone(
    client, user, fridge, session_factory
):
    """О 21:00 UTC останнього дня в Києві ще цей день або вже наступний."""
    with session_factory() as db:
        service = ExpiryService(db)
        assert service.refresh_all(moment(EXPIRES_ON, 20)) == 0
        assert service.refresh_all(moment(EXPIRES_ON, 23)) == 1
        assert service.refresh_all(moment(EXPIRES_ON, 23)) == 0
    assert get_batch(client, user, fridge)["status"] == "expired"
    assert history(client, user, fridge) == [("active", "expired", "server")]
    [event] = client.get(f"{fridge['url']}/events", headers=user).json()
    assert (event["rule_code"], event["batch_id"]) == ("R-04", fridge["batch_id"])
    assert event["message"] == "Строк придатності минув: Молоко"


def test_expired_batch_can_only_be_discarded(client, user, fridge):
    url = f"{API}/batches/{fridge['batch_id']}"
    client.patch(url, json={"expires_on": "2026-01-01"}, headers=user)
    assert get_batch(client, user, fridge)["status"] == "expired"
    use = f"{url}/consumptions"
    assert client.post(use, json={"quantity": 100}, headers=user).status_code == 409
    discard = {"quantity": 1000, "kind": "discarded"}
    assert client.post(use, json=discard, headers=user).status_code == 201
    assert history(client, user, fridge) == [
        ("active", "expired", "server"),
        ("expired", "discarded", "user"),
    ]


def test_corrected_date_returns_batch_to_active(client, user, fridge):
    url = f"{API}/batches/{fridge['batch_id']}"
    client.patch(url, json={"expires_on": "2026-01-01"}, headers=user)
    fixed = client.patch(url, json={"expires_on": str(EXPIRES_ON)}, headers=user)
    assert fixed.json()["status"] == "active"
    [event] = client.get(f"{fridge['url']}/events", headers=user).json()
    assert event["ended_at"] is not None


def test_opened_package_expires_earlier(client, user, fridge):
    """Відкриті молочні продукти зберігаються 3 дні."""
    opened = datetime.now(timezone.utc) - timedelta(days=1)
    url = f"{API}/batches/{fridge['batch_id']}"
    client.patch(url, json={"opened_at": opened.isoformat()}, headers=user)
    [item] = client.get(f"{fridge['url']}/priorities", headers=user).json()
    assert item["days_left"] == 2
    old = {"opened_at": (opened - timedelta(days=5)).isoformat()}
    assert client.patch(url, json=old, headers=user).json()["status"] == "expired"


def test_default_expiry_comes_from_category_rule(client, user, fridge):
    data = {"product_id": fridge["product_id"], "quantity": 1}
    url = f"{fridge['url']}/batches"
    batch = client.post(url, json=data, headers=user).json()
    today = Localizer("uk", "Europe/Kyiv", "metric").today()
    assert batch["expires_on"] == str(today + timedelta(days=14))


def test_default_expiry_needs_rule(client, user, admin, fridge):
    names = {"name_uk": "Напої", "name_en": "Drinks"}
    category = client.post(f"{API}/categories", json=names, headers=admin).json()
    product = {"category_id": category["id"], "name": "Сік", "unit": "ml"}
    product_id = client.post(f"{API}/products", json=product, headers=user).json()["id"]
    data = {"product_id": product_id, "quantity": 1}
    response = client.post(f"{fridge['url']}/batches", json=data, headers=user)
    assert (response.status_code, response.json()["code"]) == (422, "invalid_data")


@pytest.mark.parametrize("name", ["Mars/Base", "", "../etc"])
def test_unknown_timezone_is_rejected(client, user, name):
    response = client.patch(f"{API}/users/me", json={"timezone": name}, headers=user)
    assert response.status_code == 422


def test_whole_batch_used(client, user, fridge, session_factory):
    url = f"{API}/batches/{fridge['batch_id']}/consumptions"
    client.post(url, json={"quantity": 1000}, headers=user)
    assert history(client, user, fridge) == [("active", "used", "user")]
    with session_factory() as db:
        assert ExpiryService(db).refresh_all(moment(EXPIRES_ON, 23)) == 0
        assert db.query(models.StorageEvent).count() == 0
