from app import models

from .conftest import API


def test_password_and_token_are_not_stored_in_plain_text(client, user, session_factory):
    with session_factory() as db:
        stored = db.query(models.User).filter_by(email="user@example.com").one()
        assert "user-password" not in stored.password_hash
        token = user["Authorization"].removeprefix("Bearer ")
        assert db.query(models.AccessToken).filter_by(token_hash=token).count() == 0


def test_email_is_unique_regardless_of_case(client, user):
    data = {"email": "USER@example.com", "password": "other-password"}
    response = client.post(f"{API}/auth/register", json=data)
    assert response.status_code == 409
    assert response.json()["code"] == "conflict"


def test_wrong_password_and_missing_token(client, user):
    data = {"email": "user@example.com", "password": "wrong-password"}
    assert client.post(f"{API}/auth/login", json=data).status_code == 401
    assert client.get(f"{API}/users/me").status_code == 401


def test_logout_revokes_token(client, user):
    assert client.post(f"{API}/auth/logout", headers=user).status_code == 204
    assert client.get(f"{API}/users/me", headers=user).status_code == 401


def test_update_locale(client, user):
    response = client.patch(f"{API}/users/me", json={"locale": "en"}, headers=user)
    assert response.json()["locale"] == "en"


def test_delete_account_removes_related_data(client, user, fridge, session_factory):
    client.post(
        f"{API}/batches/{fridge['batch_id']}/consumptions",
        json={"quantity": 1},
        headers=user,
    )
    assert client.delete(f"{API}/users/me", headers=user).status_code == 204
    with session_factory() as db:
        for model in (models.Refrigerator, models.Batch, models.Device, models.Shelf):
            assert db.query(model).count() == 0
        assert db.query(models.Consumption).count() == 0
        assert db.query(models.Product).count() == 1
