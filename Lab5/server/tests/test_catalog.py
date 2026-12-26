from .conftest import API

CATEGORY = {"name_uk": "Риба", "name_en": "Fish"}


def test_category_crud_by_admin(client, admin):
    created = client.post(f"{API}/categories", json=CATEGORY, headers=admin)
    assert created.status_code == 201
    url = f"{API}/categories/{created.json()['id']}"
    changed = {**CATEGORY, "name_uk": "Риба та морепродукти"}
    response = client.put(url, json=changed, headers=admin)
    assert response.json()["name_uk"] == changed["name_uk"]
    assert client.delete(url, headers=admin).status_code == 204
    assert client.delete(url, headers=admin).status_code == 404


def test_category_change_is_forbidden_for_user(client, user):
    response = client.post(f"{API}/categories", json=CATEGORY, headers=user)
    assert response.status_code == 403


def test_put_rule_creates_then_updates(client, admin):
    category = client.post(f"{API}/categories", json=CATEGORY, headers=admin).json()
    url = f"{API}/categories/{category['id']}/rules/sealed"
    rule = {"min_temperature": 0, "max_temperature": 2, "shelf_life_days": 3}
    assert client.put(url, json=rule, headers=admin).status_code == 200
    rule["max_temperature"] = 3.5
    assert client.put(url, json=rule, headers=admin).json()["max_temperature"] == 3.5
    listed = client.get(f"{API}/categories", headers=admin).json()[-1]
    assert len(listed["rules"]) == 1


def test_rule_with_wrong_range_is_rejected(client, admin):
    rule = {"min_temperature": 9, "max_temperature": 2, "shelf_life_days": 3}
    response = client.put(f"{API}/categories/1/rules/sealed", json=rule, headers=admin)
    assert response.status_code == 422


def test_product_search_and_unique_barcode(client, user, fridge):
    found = client.get(f"{API}/products?barcode=4820000000017", headers=user).json()
    assert [item["name"] for item in found] == ["Молоко"]
    assert client.get(f"{API}/products?name=%25", headers=user).json() == []
    copy = {k: v for k, v in found[0].items() if k != "id"}
    response = client.post(f"{API}/products", json=copy, headers=user)
    assert response.status_code == 409


def test_product_update_and_protected_delete(client, admin, user, fridge):
    url = f"{API}/products/{fridge['product_id']}"
    data = {"category_id": 1, "name": "Молоко 2,5 %", "unit": "ml"}
    assert client.put(url, json=data, headers=admin).json()["name"] == "Молоко 2,5 %"
    assert client.delete(url, headers=admin).status_code == 409
    assert client.delete(f"{API}/categories/1", headers=admin).status_code == 409
    batch = f"{API}/batches/{fridge['batch_id']}"
    assert client.delete(batch, headers=user).status_code == 204
    assert client.delete(url, headers=admin).status_code == 204
