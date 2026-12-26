"""Спільні засоби тестів: порожня БД для кожного тесту.

Типово це SQLite. Змінна TEST_DATABASE_URL задає адресу тестової бази
PostgreSQL; усі її дані буде видалено.
"""

import os
from contextlib import contextmanager
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.session import build_engine, get_db
from app.main import app
from scripts.seed import seed

API = "/api/v1"
EXPIRES_ON = date.today() + timedelta(days=20)
ADMIN = {"email": "admin@example.com", "password": "admin-password"}


TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")


@contextmanager
def empty_database(sqlite_file=None):
    """Надає порожню базу: PostgreSQL, файл SQLite або SQLite у пам'яті."""
    if TEST_DATABASE_URL:
        engine = build_engine(TEST_DATABASE_URL)
        Base.metadata.drop_all(engine)
    elif sqlite_file:
        engine = build_engine(f"sqlite:///{sqlite_file}")
    else:
        engine = build_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        if TEST_DATABASE_URL:
            Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def database():
    with empty_database() as engine:
        yield engine


@pytest.fixture
def session_factory(database):
    factory = sessionmaker(bind=database, expire_on_commit=False)
    with factory() as db:
        seed(db, **ADMIN)
    return factory


@pytest.fixture
def client(session_factory):
    def override():
        with session_factory() as db:
            yield db

    app.dependency_overrides[get_db] = override
    yield TestClient(app)
    app.dependency_overrides.clear()


def login(client, email, password):
    response = client.post(
        f"{API}/auth/login", json={"email": email, "password": password}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def admin(client):
    return login(client, **ADMIN)


@pytest.fixture
def make_user(client):
    def create(email):
        data = {"email": email, "password": "user-password"}
        assert client.post(f"{API}/auth/register", json=data).status_code == 201
        return login(client, **data)

    return create


@pytest.fixture
def user(make_user):
    return make_user("user@example.com")


@pytest.fixture
def make_fridge(client, user):
    """Створює холодильник із полицею та пристроєм."""

    def post(path, data):
        response = client.post(f"{API}{path}", json=data, headers=user)
        assert response.status_code == 201, response.text
        return response.json()

    def create(serial_number):
        fridge_id = post("/refrigerators", {"name": "Кухня"})["id"]
        base = f"/refrigerators/{fridge_id}"
        shelf = post(f"{base}/shelves", {"position": 1, "name": "Верхня"})
        device = post(f"{base}/device", {"serial_number": serial_number})
        return {
            "id": fridge_id,
            "url": f"{API}{base}",
            "shelf_id": shelf["id"],
            "device": {"X-Device-Key": device["device_key"]},
        }

    return create


@pytest.fixture
def fridge(client, user, make_fridge):
    """Холодильник із полицею, пристроєм, продуктом і партією."""

    def post(url, data):
        response = client.post(url, json=data, headers=user)
        assert response.status_code == 201, response.text
        return response.json()["id"]

    result = make_fridge("ESP32-0001")
    product = {"category_id": 1, "name": "Молоко", "barcode": "4820000000017"}
    product_id = post(f"{API}/products", {**product, "unit": "ml"})
    batch = {"product_id": product_id, "shelf_id": result["shelf_id"]}
    batch |= {"quantity": 1000, "expires_on": str(EXPIRES_ON)}
    batch_id = post(f"{result['url']}/batches", batch)
    return result | {"product_id": product_id, "batch_id": batch_id}
