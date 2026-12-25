from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app import models
from app.core.errors import ConflictError
from app.db.base import Base
from app.db.session import build_engine
from app.repositories import BatchRepository

from .conftest import API, EXPIRES_ON


def consume(client, user, fridge, **data):
    url = f"{API}/batches/{fridge['batch_id']}/consumptions"
    return client.post(url, json=data, headers=user)


def test_refrigerator_and_shelf_crud(client, user, fridge):
    assert client.get(fridge["url"], headers=user).json()["name"] == "Кухня"
    renamed = client.put(fridge["url"], json={"name": "Дача"}, headers=user)
    assert renamed.json()["name"] == "Дача"
    shelf = f"{fridge['url']}/shelves/{fridge['shelf_id']}"
    data = {"position": 2, "name": "Середня"}
    assert client.put(shelf, json=data, headers=user).json()["position"] == 2
    assert client.delete(shelf, headers=user).status_code == 204
    batch = client.get(f"{API}/batches/{fridge['batch_id']}", headers=user).json()
    assert batch["shelf_id"] is None
    assert client.delete(fridge["url"], headers=user).status_code == 204
    assert client.get(fridge["url"], headers=user).status_code == 404


def test_other_user_cannot_see_data(client, fridge, make_user):
    stranger = make_user("stranger@example.com")
    urls = [fridge["url"], f"{API}/batches/{fridge['batch_id']}"]
    urls += [f"{fridge['url']}/{name}" for name in ("batches", "readings", "device")]
    for url in urls:
        assert client.get(url, headers=stranger).status_code == 404
    assert client.get(f"{API}/refrigerators", headers=stranger).json() == []


def test_batches_are_sorted_and_filtered(client, user, fridge):
    data = {"product_id": fridge["product_id"], "quantity": 200}
    sooner = EXPIRES_ON - timedelta(days=10)
    data["expires_on"] = str(sooner)
    url = f"{fridge['url']}/batches"
    assert client.post(url, json=data, headers=user).status_code == 201
    dates = [item["expires_on"] for item in client.get(url, headers=user).json()]
    assert dates == [str(sooner), str(EXPIRES_ON)]
    filtered = client.get(f"{url}?expires_before={sooner}", headers=user).json()
    assert len(filtered) == 1


def test_batch_cannot_be_added_in_future(client, user, fridge):
    data = {"product_id": fridge["product_id"], "quantity": 1}
    data["added_at"] = "2099-01-01T00:00:00Z"
    url = f"{fridge['url']}/batches"
    assert client.post(url, json=data, headers=user).status_code == 422


def test_batch_partial_update(client, user, fridge):
    url = f"{API}/batches/{fridge['batch_id']}"
    opened = {"opened_at": "2026-12-24T12:00:00+02:00"}
    batch = client.patch(url, json=opened, headers=user).json()
    assert batch["opened_at"] == "2026-12-24T10:00:00Z"
    assert batch["shelf_id"] == fridge["shelf_id"]
    for wrong in ({"expires_on": None}, {"quantity_left": 5}):
        assert client.patch(url, json=wrong, headers=user).status_code == 422


def test_consumption_until_empty(client, user, fridge):
    assert consume(client, user, fridge, quantity=400).status_code == 201
    assert consume(client, user, fridge, quantity=700).status_code == 409
    url = f"{API}/batches/{fridge['batch_id']}"
    batch = client.get(url, headers=user).json()
    assert (batch["quantity_left"], batch["status"]) == (600, "active")
    last = consume(client, user, fridge, quantity=600, kind="discarded")
    assert last.status_code == 201
    batch = client.get(url, headers=user).json()
    assert (batch["quantity_left"], batch["status"]) == (0, "discarded")
    assert consume(client, user, fridge, quantity=1).status_code == 409
    history = client.get(f"{url}/consumptions", headers=user).json()
    assert [item["quantity"] for item in history] == [400, 600]


def test_fractional_quantities_are_exact(client, user, fridge):
    for _ in range(3):
        assert consume(client, user, fridge, quantity=0.1).status_code == 201
    assert consume(client, user, fridge, quantity=999.7).status_code == 201
    batch = client.get(f"{API}/batches/{fridge['batch_id']}", headers=user).json()
    assert (batch["quantity_left"], batch["status"]) == (0, "used")


@pytest.mark.parametrize("quantity", [0, -5, 0.0001])
def test_wrong_quantity_is_rejected(client, user, fridge, quantity):
    assert consume(client, user, fridge, quantity=quantity).status_code == 422


def test_shelf_must_belong_to_refrigerator(client, user, fridge):
    other = client.post(
        f"{API}/refrigerators", json={"name": "Гараж"}, headers=user
    ).json()
    data = {"product_id": fridge["product_id"], "quantity": 1}
    data |= {"expires_on": "2027-01-01", "shelf_id": fridge["shelf_id"]}
    url = f"{API}/refrigerators/{other['id']}/batches"
    assert client.post(url, json=data, headers=user).status_code == 404


def test_database_rejects_negative_rest(fridge, session_factory):
    with session_factory() as db:
        db.get(models.Batch, fridge["batch_id"]).quantity_left = -1
        with pytest.raises(IntegrityError):
            db.commit()


def test_parallel_consumption_never_exceeds_rest(tmp_path):
    """20 потоків списують по 100 з партії 1000: успішними мають бути 10."""
    engine = build_engine(f"sqlite:///{tmp_path / 'parallel.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        db.add(models.User(id=1, email="a@example.com", password_hash="-"))
        db.add(models.Category(id=1, name_uk="Молочні", name_en="Dairy"))
        db.flush()
        db.add(models.Refrigerator(id=1, owner_id=1, name="Кухня"))
        db.add(models.Product(id=1, category_id=1, name="Молоко", unit="ml"))
        db.flush()
        batch = models.Batch(id=1, refrigerator_id=1, product_id=1)
        batch.quantity_initial = batch.quantity_left = Decimal(1000)
        batch.expires_on = date(2027, 1, 10)
        db.add(batch)
        db.commit()

    def consume_once(_):
        with factory() as db:
            repository = BatchRepository(db)
            try:
                repository.consume(repository.get(1), 1, Decimal(100), "used")
            except ConflictError:
                return False
            return True

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(consume_once, range(20)))
    assert results.count(True) == 10
    with factory() as db:
        assert db.get(models.Batch, 1).quantity_left == 0
        assert db.get(models.Batch, 1).status == "used"
        assert db.query(models.Consumption).count() == 10
    engine.dispose()
