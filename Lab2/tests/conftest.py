"""Спільні засоби тестів: окрема БД у пам'яті для кожного тесту."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.session import build_engine, get_db
from app.main import app
from scripts.seed import seed

API = "/api/v1"
ADMIN = {"email": "admin@example.com", "password": "admin-password"}


@pytest.fixture
def session_factory():
    engine = build_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        seed(db, **ADMIN)
    yield factory
    engine.dispose()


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
def fridge(client, user):
    """Холодильник із полицею, продуктом, партією та пристроєм."""

    def post(path, data):
        response = client.post(f"{API}{path}", json=data, headers=user)
        assert response.status_code == 201, response.text
        return response.json()

    fridge_id = post("/refrigerators", {"name": "Кухня"})["id"]
    base = f"/refrigerators/{fridge_id}"
    shelf_id = post(f"{base}/shelves", {"position": 1, "name": "Верхня"})["id"]
    product = {"category_id": 1, "name": "Молоко", "barcode": "4820000000017"}
    product_id = post("/products", {**product, "unit": "ml"})["id"]
    batch = {"product_id": product_id, "shelf_id": shelf_id, "quantity": 1000}
    batch_id = post(f"{base}/batches", {**batch, "expires_on": "2027-01-10"})["id"]
    key = post(f"{base}/device", {"serial_number": "ESP32-0001"})["device_key"]
    return {
        "id": fridge_id,
        "url": f"{API}{base}",
        "shelf_id": shelf_id,
        "product_id": product_id,
        "batch_id": batch_id,
        "device": {"X-Device-Key": key},
    }
