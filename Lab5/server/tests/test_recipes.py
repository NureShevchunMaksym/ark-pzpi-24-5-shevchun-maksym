"""Каталог рецептів, добір за наявними продуктами та мовна модель."""

import json
from datetime import timedelta

import pytest

from app.api.v1.analysis import get_assistant
from app.core.i18n import Localizer
from app.main import app
from app.services import llm

from .conftest import API


@pytest.fixture
def stock(client, user, fridge):
    """Додає партію продукту, пов'язаного з інгредієнтом каталогу."""
    items = client.get(f"{API}/ingredients", headers=user).json()
    ids = {item["name_en"]: item["id"] for item in items}

    def add(name, quantity, unit, days):
        product = {"category_id": 1, "ingredient_id": ids[name], "unit": unit}
        product["name"] = f"Brand {name}"
        saved = client.post(f"{API}/products", json=product, headers=user).json()
        today = Localizer("uk", "Europe/Kyiv", "metric").today()
        batch = {"product_id": saved["id"], "quantity": quantity}
        batch["expires_on"] = str(today + timedelta(days=days))
        url = f"{fridge['url']}/batches"
        assert client.post(url, json=batch, headers=user).status_code == 201

    return add


def suggest(client, user, fridge, **params):
    response = client.get(f"{fridge['url']}/recipes", params=params, headers=user)
    assert response.status_code == 200, response.text
    return response.json()


def test_only_possible_recipes_are_suggested(client, user, fridge, stock):
    stock("Tomatoes", 400, "g", 5)
    stock("Cucumbers", 150, "g", 5)
    assert suggest(client, user, fridge) == []
    stock("Cucumbers", 50, "g", 6)
    [recipe] = suggest(client, user, fridge)
    assert (recipe["name"], recipe["source"]) == ("Овочевий салат", "catalog")


def test_urgent_products_come_first(client, user, fridge, stock):
    stock("Tomatoes", 400, "g", 7)
    stock("Cucumbers", 400, "g", 7)
    stock("Milk", 500, "ml", 0)
    stock("Eggs", 6, "pcs", 3)
    recipes = suggest(client, user, fridge)
    assert [item["name"] for item in recipes] == ["Омлет", "Овочевий салат"]
    # Середнє пріоритетів: молоко 60, яйця 30.
    assert recipes[0]["score"] == 45
    assert len(suggest(client, user, fridge, limit=1)) == 1


def test_expired_products_are_not_used(client, user, fridge, stock):
    stock("Milk", 500, "ml", -1)
    stock("Eggs", 6, "pcs", 3)
    assert suggest(client, user, fridge) == []


def test_unit_must_match(client, user, fridge, stock):
    stock("Milk", 500, "ml", 3)
    stock("Eggs", 500, "g", 3)
    assert suggest(client, user, fridge) == []


def test_recipe_catalog_is_managed_by_admin(client, user, admin):
    url = f"{API}/recipes"
    part = {"ingredient_id": 1, "quantity": 200, "unit": "ml"}
    data = {"name_uk": "Какао", "name_en": "Cocoa", "ingredients": [part]}
    data |= {"steps_uk": "Підігрійте молоко.", "steps_en": "Warm the milk."}
    assert client.post(url, json=data, headers=user).status_code == 403
    recipe = client.post(url, json=data, headers=admin)
    assert recipe.status_code == 201
    one = f"{url}/{recipe.json()['id']}"
    data["ingredients"] = [part | {"quantity": 300}, part | {"ingredient_id": 2}]
    changed = client.put(one, json=data, headers=admin).json()
    assert [item["quantity"] for item in changed["ingredients"]] == [300, 200]
    data["ingredients"] = [part, part]
    assert client.put(one, json=data, headers=admin).status_code == 409
    data["ingredients"] = [part | {"ingredient_id": 999}]
    assert client.put(one, json=data, headers=admin).status_code == 404
    ingredient = f"{API}/ingredients/1"
    assert client.delete(ingredient, headers=admin).status_code == 409
    assert client.delete(one, headers=admin).status_code == 204
    assert all(
        item["name_en"] != "Cocoa" for item in client.get(url, headers=user).json()
    )


@pytest.fixture
def model_api(client):
    """Справжній клієнт бібліотеки з підробленою відповіддю мережі."""
    anthropic = pytest.importorskip("anthropic")
    httpx = pytest.importorskip("httpx2")
    state = {"requests": [], "products": [], "status": 200, "stop": "end_turn"}

    def answer(request):
        state["requests"].append(json.loads(request.content))
        if state["status"] != 200:
            error = {"type": "api_error", "message": "error"}
            body = {"type": "error", "error": error}
            return httpx.Response(state["status"], json=body)
        recipe = {"name": "Сирники", "steps": "...", "products": state["products"]}
        body = {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": llm.MODEL,
            "content": [{"type": "text", "text": json.dumps(recipe)}],
            "stop_reason": state["stop"],
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
        return httpx.Response(200, json=body)

    network = anthropic.DefaultHttpxClient(transport=httpx.MockTransport(answer))
    helper = llm.RecipeAssistant(
        anthropic.Anthropic(api_key="test", http_client=network, max_retries=0)
    )
    app.dependency_overrides[get_assistant] = lambda: helper
    return state


def test_model_receives_only_product_names(client, user, fridge, stock, model_api):
    stock("Milk", 500, "ml", 0)
    model_api["products"] = ["Brand Milk"]
    [recipe] = suggest(client, user, fridge, use_llm=True)
    assert (recipe["source"], recipe["name"], recipe["score"]) == ("llm", "Сирники", 60)
    [request] = model_api["requests"]
    message = {"role": "user", "content": "Brand Milk\nМолоко"}
    assert request["messages"] == [message]
    assert request["output_config"]["effort"] == "low"
    assert request["output_config"]["format"]["type"] == "json_schema"
    suggest(client, user, fridge, use_llm=True)
    assert len(model_api["requests"]) == 1  # друга відповідь - з кешу


def test_model_is_not_called_without_permission(client, user, fridge, model_api):
    suggest(client, user, fridge)
    assert model_api["requests"] == []


@pytest.mark.parametrize(
    "failure",
    [
        {"products": ["Лобстер"]},
        {"products": []},
        {"status": 500},
        {"status": 401},
        {"stop": "refusal"},
    ],
)
def test_catalog_replaces_failed_model(client, user, fridge, stock, model_api, failure):
    stock("Milk", 500, "ml", 1)
    stock("Eggs", 6, "pcs", 1)
    model_api["products"] = ["Brand Milk"]
    model_api.update(failure)
    recipes = suggest(client, user, fridge, use_llm=True)
    assert [item["source"] for item in recipes] == ["catalog"]


def test_catalog_works_without_model(client, user, fridge, stock):
    app.dependency_overrides[get_assistant] = lambda: None
    stock("Milk", 500, "ml", 1)
    stock("Eggs", 6, "pcs", 1)
    assert len(suggest(client, user, fridge, use_llm=True)) == 1
