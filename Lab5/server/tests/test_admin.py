"""Функції адміністрування."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1.admin import backup_directory
from app.db.base import Base, utc_now
from app.db.session import build_engine, get_db
from app.main import app
from app.services import backup
from app.services.backup import BackupService
from scripts.seed import seed

from .conftest import ADMIN, API, empty_database, login

URL = f"{API}/admin"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/users"),
        ("PATCH", "/users/1"),
        ("GET", "/settings"),
        ("GET", "/export"),
        ("POST", "/import"),
        ("GET", "/backups"),
        ("POST", "/backups"),
        ("GET", "/actions"),
    ],
)
def test_functions_require_admin(client, user, method, path):
    assert client.request(method, URL + path, headers=user).status_code == 403
    assert client.request(method, URL + path).status_code == 401


def test_blocked_user_loses_access(client, user, admin):
    [found] = client.get(f"{URL}/users?email=USER@", headers=admin).json()
    url = f"{URL}/users/{found['id']}"
    blocked = client.patch(url, json={"is_active": False}, headers=admin)
    assert blocked.json()["is_active"] is False
    assert client.get(f"{API}/users/me", headers=user).status_code == 401
    credentials = {"email": "user@example.com", "password": "user-password"}
    response = client.post(f"{API}/auth/login", json=credentials)
    assert response.status_code == 403
    client.patch(url, json={"is_active": True}, headers=admin)
    assert login(client, **credentials)


def test_role_and_removal(client, user, admin):
    promoted = client.patch(f"{URL}/users/2", json={"role": "admin"}, headers=admin)
    assert promoted.json()["role"] == "admin"
    assert client.get(f"{URL}/users", headers=user).status_code == 200
    assert client.delete(f"{URL}/users/2", headers=admin).status_code == 204
    assert client.get(f"{API}/users/me", headers=user).status_code == 401


def test_admin_cannot_change_himself(client, admin):
    for data in ({"role": "user"}, {"is_active": False}):
        response = client.patch(f"{URL}/users/1", json=data, headers=admin)
        assert response.status_code == 409
    assert client.delete(f"{URL}/users/1", headers=admin).status_code == 409


def test_settings_are_validated_together(client, admin):
    url = f"{URL}/settings"
    assert client.get(url, headers=admin).json()["weight_expiry"] == 50
    changed = client.patch(url, json={"door_minutes": 5}, headers=admin)
    assert changed.json()["door_minutes"] == 5
    for wrong in ({"level_soon": 90}, {"unknown": 1}, {"weight_door": -1}):
        response = client.patch(url, json=wrong, headers=admin)
        assert response.status_code == 422, wrong
        assert response.json()["code"] == "invalid_data"
    current = client.get(url, headers=admin).json()
    assert (current["door_minutes"], current["level_soon"]) == (5, 35)


def test_actions_are_logged(client, admin):
    client.patch(f"{URL}/settings", json={"door_minutes": 5}, headers=admin)
    client.patch(f"{URL}/settings", json={"door_minutes": -5}, headers=admin)
    names = {"name_uk": "Напої", "name_en": "Drinks"}
    client.post(f"{API}/categories", json=names, headers=admin)
    actions = client.get(f"{URL}/actions", headers=admin).json()
    assert [(item["user_id"], item["action"]) for item in actions] == [
        (1, "POST /api/v1/categories"),
        (1, "PATCH /api/v1/admin/settings"),
    ]


def test_export_can_be_imported_to_empty_system(client, admin, fridge):
    client.patch(f"{URL}/settings", json={"door_minutes": 5}, headers=admin)
    exported = client.get(f"{URL}/export", headers=admin).json()
    assert len(exported["recipes"]) == 4
    assert exported["products"][0]["barcode"] == "4820000000017"

    engine = build_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as db:
        seed(db, **ADMIN)
        for name in ("recipes", "ingredients", "categories"):
            db.execute(Base.metadata.tables[name].delete())
        db.commit()

        def override():
            yield db

        app.dependency_overrides[get_db] = override
        other = TestClient(app)
        headers = login(other, **ADMIN)
        for _ in range(2):  # повторний імпорт не створює дублікатів
            result = other.post(f"{URL}/import", json=exported, headers=headers)
            assert result.status_code == 200, result.text
        assert other.get(f"{URL}/export", headers=headers).json() == exported
    engine.dispose()


def test_failed_import_changes_nothing(client, admin):
    before = client.get(f"{URL}/export", headers=admin).json()
    drinks = {"name_uk": "Напої", "name_en": "Drinks"}
    product = {"name": "Сік", "unit": "ml", "category": "Unknown"}
    twin = {"name_uk": "Молочні продукти", "name_en": "Dairy 2"}
    cases = [
        ({"categories": [drinks], "products": [product]}, 422),
        ({"categories": [drinks, twin]}, 409),
        ({"categories": [drinks], "settings": {"level_soon": 99}}, 422),
        ({"version": 2}, 422),
    ]
    for data, status in cases:
        response = client.post(f"{URL}/import", json=data, headers=admin)
        assert response.status_code == status, data
    assert client.get(f"{URL}/export", headers=admin).json() == before


@pytest.fixture
def file_client(tmp_path):
    """Сервер із базою у файлі та текою резервних копій."""
    with empty_database(tmp_path / "live.db") as engine:
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        with factory() as db:
            seed(db, **ADMIN)

        def override():
            with factory() as db:
                yield db

        app.dependency_overrides[get_db] = override
        app.dependency_overrides[backup_directory] = lambda: tmp_path / "backups"
        yield TestClient(app)
        app.dependency_overrides.clear()


def category_names(client, headers):
    items = client.get(f"{API}/categories", headers=headers).json()
    return {item["name_en"] for item in items}


def test_backup_and_restore(file_client):
    admin = login(file_client, **ADMIN)
    assert file_client.get(f"{URL}/backups", headers=admin).json() == []
    backup = file_client.post(f"{URL}/backups", headers=admin).json()
    drinks = {"name_uk": "Напої", "name_en": "Drinks"}
    file_client.post(f"{API}/categories", json=drinks, headers=admin)

    url = f"{URL}/backups/{backup['name']}/restore"
    result = file_client.post(url, headers=admin)
    assert result.status_code == 200, result.text
    assert file_client.get(f"{API}/users/me", headers=admin).status_code == 401
    admin = login(file_client, **ADMIN)
    assert "Drinks" not in category_names(file_client, admin)
    [action] = file_client.get(f"{URL}/actions", headers=admin).json()
    assert action["action"].endswith("/restore")

    previous = result.json()["previous_state"]
    file_client.post(f"{URL}/backups/{previous}/restore", headers=admin)
    admin = login(file_client, **ADMIN)
    assert "Drinks" in category_names(file_client, admin)


def test_unsuitable_backup_is_rejected(file_client, tmp_path):
    admin = login(file_client, **ADMIN)
    folder = tmp_path / "backups"
    copy = file_client.post(f"{URL}/backups", headers=admin).json()["name"]
    content = (folder / copy).read_bytes()
    foreign = copy.replace("backup-", "daily-")
    (folder / foreign).write_bytes(content.replace(b"password_hash", b"password_text"))
    (folder / copy).write_bytes(b"not a database" * 100)
    for name in (copy, foreign):
        url = f"{URL}/backups/{name}/restore"
        assert file_client.post(url, headers=admin).status_code == 409
    assert len(category_names(file_client, admin)) == 5


@pytest.mark.parametrize("name", ["live.db", "..%2Flive.db", "..%5Clive.db"])
def test_backup_name_cannot_leave_folder(file_client, tmp_path, name):
    outside = tmp_path / "live.db"
    outside.touch()
    admin = login(file_client, **ADMIN)
    response = file_client.delete(f"{URL}/backups/{name}", headers=admin)
    assert response.status_code in (404, 405)
    assert outside.exists()


def test_daily_backup_is_created_once_and_old_copies_are_deleted(
    session_factory, tmp_path, monkeypatch
):
    with session_factory() as db:
        service = BackupService(db, tmp_path)
        manual = service.create()
        now = utc_now()
        for day in range(4):
            moment = now + timedelta(days=day, seconds=day)
            monkeypatch.setattr(backup, "utc_now", lambda moment=moment: moment)
            assert service.run_daily(kept=2) is not None
            assert service.run_daily(kept=2) is None
        names = [copy.name for copy in service.list()]
    assert [name.split("-")[0] for name in names] == ["daily", "daily", "backup"]
    assert names[-1] == manual.name


def test_failed_restore_keeps_data(file_client, tmp_path):
    """Обрізаний файл не проходить перевірку, і база лишається незмінною."""
    admin = login(file_client, **ADMIN)
    name = file_client.post(f"{URL}/backups", headers=admin).json()["name"]
    path = tmp_path / "backups" / name
    path.write_bytes(path.read_bytes()[: path.stat().st_size // 2])
    response = file_client.post(f"{URL}/backups/{name}/restore", headers=admin)
    assert response.status_code == 409
    assert len(category_names(file_client, admin)) == 5
