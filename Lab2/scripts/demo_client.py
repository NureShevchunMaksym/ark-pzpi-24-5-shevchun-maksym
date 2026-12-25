"""Демонстрація взаємодії клієнтів із сервером.

Імітує мобільний застосунок (токен користувача) та пристрій ESP32
(ключ пристрою). Використовує лише стандартну бібліотеку Python.

Запуск: python scripts/demo_client.py --pause
"""

import argparse
import json
import secrets
import sys
from datetime import date, datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


class Client:
    def __init__(self, base_url: str, pause: bool):
        self.base_url = base_url
        self.pause = pause

    def step(self, title: str) -> None:
        if self.pause:
            input("\nНатисніть Enter, щоб продовжити...")
        print(f"\n=== {title} ===")

    def call(self, method, path, body=None, headers=None, expected=200):
        """Надсилає запит, друкує обмін і перевіряє код відповіді."""
        print(f"\n> {method} {path}")
        payload = None
        if body is not None:
            print(json.dumps(body, ensure_ascii=False, indent=2))
            payload = json.dumps(body).encode()
        request = Request(
            self.base_url + path,
            data=payload,
            method=method,
            headers={"Content-Type": "application/json", **(headers or {})},
        )
        try:
            with urlopen(request, timeout=10) as response:
                status, raw = response.status, response.read()
        except HTTPError as error:
            status, raw = error.code, error.read()
        answer = json.loads(raw) if raw else None
        print(f"< {status}")
        if answer is not None:
            print(json.dumps(answer, ensure_ascii=False, indent=2))
        if status != expected:
            sys.exit(f"Очікувався код {expected}, отримано {status}")
        return answer


def run(client: Client) -> None:
    run_id = secrets.token_hex(3)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    account = {"email": f"demo-{run_id}@example.com", "password": "demo-password"}

    client.step("1. Реєстрація та вхід користувача")
    client.call("POST", "/auth/register", account, expected=201)
    client.call("GET", "/users/me", expected=401)
    token = client.call("POST", "/auth/login", account)["access_token"]
    user = {"Authorization": f"Bearer {token}"}

    client.step("2. Холодильник, полиця та реєстрація пристрою")
    fridge = client.call(
        "POST", "/refrigerators", {"name": "Кухня"}, user, expected=201
    )
    base = f"/refrigerators/{fridge['id']}"
    shelf = client.call(
        "POST", f"{base}/shelves", {"position": 1, "name": "Верхня"}, user, 201
    )
    serial = {"serial_number": f"ESP32-{run_id}"}
    key = client.call("POST", f"{base}/device", serial, user, 201)["device_key"]
    device = {"X-Device-Key": key}

    client.step("3. Довідник: пошук продукту за штрихкодом")
    category = client.call("GET", "/categories", headers=user)[0]
    barcode = "4820000000017"
    found = client.call("GET", f"/products?barcode={barcode}", headers=user)
    if found:
        product = found[0]
    else:
        new = {"category_id": category["id"], "name": "Молоко 2,5 %"}
        new |= {"barcode": barcode, "unit": "ml"}
        product = client.call("POST", "/products", new, user, 201)

    client.step("4. Партія продукту та часткове використання")
    batch = {"product_id": product["id"], "shelf_id": shelf["id"], "quantity": 1000}
    batch["expires_on"] = str(date.today() + timedelta(days=5))
    batch_id = client.call("POST", f"{base}/batches", batch, user, 201)["id"]
    usage = f"/batches/{batch_id}/consumptions"
    client.call("POST", usage, {"quantity": 250}, user, 201)
    client.call("POST", usage, {"quantity": 900}, user, 409)
    client.call("GET", f"/batches/{batch_id}", headers=user)

    client.step("5. Пристрій передає пакет вимірювань")
    reading = {
        "message_id": "m-1",
        "temperature": 4.6,
        "humidity": 62.5,
        "door_open": False,
        "recorded_at": now.isoformat(),
        "weights": [{"shelf_id": shelf["id"], "weight_g": 772.0}],
    }
    broken = reading | {"message_id": "m-2", "temperature": 85, "weights": []}
    package = {"readings": [reading, broken]}
    client.call("POST", "/device/readings", package, device)

    client.step("6. Повторне передавання після втрати зв'язку")
    client.call("POST", "/device/readings", package, device)

    client.step("7. Пристрій передає подію: двері відчинені понад 2 хвилини")
    event = {"message_id": "e-1", "rule_code": "R-02"}
    event["started_at"] = (now - timedelta(minutes=3)).isoformat()
    client.call("POST", "/device/events", event, device, 204)

    client.step("8. Користувач переглядає дані, отримані від пристрою")
    client.call("GET", f"{base}/readings", headers=user)
    since = quote((now + timedelta(hours=1)).isoformat())
    client.call("GET", f"{base}/readings?since={since}", headers=user)
    client.call("GET", f"{base}/events", headers=user)

    client.step("9. Перевірка прав доступу")
    category_data = {"name_uk": "Риба", "name_en": "Fish"}
    client.call("POST", "/categories", category_data, user, 403)
    client.call("GET", "/refrigerators/999999", headers=user, expected=404)

    client.step("10. Вихід: токен більше не діє")
    client.call("POST", "/auth/logout", headers=user, expected=204)
    client.call("GET", "/users/me", headers=user, expected=401)
    print("\nУсі відповіді сервера збігаються з очікуваними.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Демонстрація роботи API")
    parser.add_argument("--url", default="http://127.0.0.1:8000/api/v1")
    parser.add_argument("--pause", action="store_true", help="Пауза між кроками")
    arguments = parser.parse_args()
    try:
        run(Client(arguments.url, arguments.pause))
    except URLError as error:
        sys.exit(f"Сервер недоступний: {error.reason}")
