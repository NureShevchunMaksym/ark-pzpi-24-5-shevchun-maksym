"""Допоміжна програма для перевірки пристрою із сервером лабораторної роботи № 3.

python scripts/demo_fridge.py prepare   створити холодильник і вивести команди
                                        налаштування пристрою
python scripts/demo_fridge.py show      показати, що отримав сервер

Використовує лише стандартну бібліотеку.
"""

import argparse
import json
import secrets
import sys
from datetime import date, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

SAVED = Path(__file__).with_name("demo_device.json")
# Короткі пороги, щоб не чекати на порушення 30 хвилин.
THRESHOLDS = {
    "temperature_limit": 5,
    "temperature_minutes": 1,
    "door_minutes": 0.5,
    "weight_change_g": 50,
}
PRODUCTS = [
    # назва, штрихкод, одиниця, категорія, інгредієнт, кількість, днів до строку
    ("Молоко 2,5 %", "4820000000017", "ml", "Dairy", "Milk", 1000, 2),
    ("Яйця С1", "4820000000024", "pcs", "Eggs", "Eggs", 10, 6),
]


class Client:
    def __init__(self, base_url: str, token: str = ""):
        self.base_url = base_url
        self.token = token

    def call(self, method: str, path: str, body=None):
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        payload = None if body is None else json.dumps(body).encode()
        request = Request(
            self.base_url + path, data=payload, method=method, headers=headers
        )
        try:
            with urlopen(request, timeout=10) as response:
                return json.loads(response.read() or "null")
        except HTTPError as error:
            sys.exit(f"{method} {path}: код {error.code}, {error.read().decode()}")


def find_product(client: Client, row: tuple) -> int:
    name, barcode, unit, category, ingredient, *_ = row
    found = client.call("GET", f"/products?barcode={barcode}")
    if found:
        return found[0]["id"]
    categories = {c["name_en"]: c["id"] for c in client.call("GET", "/categories")}
    ingredients = {i["name_en"]: i["id"] for i in client.call("GET", "/ingredients")}
    if category not in categories:
        sys.exit("Довідник порожній: спочатку виконайте scripts.seed у Lab3")
    product = {
        "name": name,
        "barcode": barcode,
        "unit": unit,
        "category_id": categories[category],
        "ingredient_id": ingredients.get(ingredient),
    }
    return client.call("POST", "/products", product)["id"]


def prepare(client: Client) -> None:
    run_id = secrets.token_hex(3)
    account = {"email": f"iot-{run_id}@example.com", "password": secrets.token_hex(8)}
    client.call("POST", "/auth/register", account)
    client.token = client.call("POST", "/auth/login", account)["access_token"]
    fridge = client.call("POST", "/refrigerators", {"name": "Кухня"})
    base = f"/refrigerators/{fridge['id']}"
    shelf = client.call("POST", f"{base}/shelves", {"position": 1, "name": "Верхня"})
    serial = {"serial_number": f"ESP32-{run_id}"}
    device = client.call("POST", f"{base}/device", serial)
    client.call("PUT", f"{base}/thresholds", THRESHOLDS)
    for row in PRODUCTS:
        batch = {
            "product_id": find_product(client, row),
            "shelf_id": shelf["id"],
            "quantity": row[5],
            "expires_on": str(date.today() + timedelta(days=row[6])),
        }
        client.call("POST", f"{base}/batches", batch)
    SAVED.write_text(json.dumps({"token": client.token, "base": base}))
    print("Холодильник створено. Команди для пристрою:\n")
    print(f"set device_key {device['device_key']}")
    print(f"set shelf_id {shelf['id']}")
    print("set report_seconds 10")
    print(f"set temp_minutes {THRESHOLDS['temperature_minutes']}")
    print(f"set door_minutes {THRESHOLDS['door_minutes']}")


def show(client: Client) -> None:
    if not SAVED.exists():
        sys.exit("Спочатку виконайте: python scripts/demo_fridge.py prepare")
    saved = json.loads(SAVED.read_text())
    client.token, base = saved["token"], saved["base"]
    print("=== Останні вимірювання ===")
    for item in client.call("GET", f"{base}/readings?limit=5"):
        weight = ", ".join(f"{w['weight_g']:.0f} г" for w in item["weights"])
        door = "відчинені" if item["door_open"] else "зачинені"
        print(
            f"  {item['recorded_at'][11:19]} UTC  {item['temperature']:.1f} °C  "
            f"{item['humidity']:.0f} %  двері {door}  {weight or 'вага невідома'}"
        )
    print("\n=== Події ===")
    for item in client.call("GET", f"{base}/events"):
        source = "пристрій" if item["source"] == "device" else "сервер"
        state = "завершено" if item["ended_at"] else "триває"
        print(f"  {item['rule_code']}  {item['message']} ({source}, {state})")
    print("\n=== Пріоритети ===")
    for item in client.call("GET", f"{base}/priorities"):
        print(f"  {item['score']:5.1f}  {item['product']:<14} {item['message']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Холодильник для перевірки пристрою")
    parser.add_argument("command", choices=["prepare", "show"])
    parser.add_argument("--url", default="http://127.0.0.1:8000/api/v1")
    arguments = parser.parse_args()
    try:
        {"prepare": prepare, "show": show}[arguments.command](Client(arguments.url))
    except URLError as error:
        sys.exit(f"Сервер недоступний: {error.reason}")
