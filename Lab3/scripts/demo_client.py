"""Демонстрація бізнес-логіки та адміністрування.

По черзі діє як пристрій ESP32, користувач і адміністратор. Порівнює код
кожної відповіді з очікуваним. Використовує лише стандартну бібліотеку.

Запуск: python scripts/demo_client.py --password <пароль адміністратора> --pause
"""

import argparse
import json
import secrets
import sys
from datetime import date, datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

NOW = datetime.now(timezone.utc).replace(microsecond=0)
PRODUCTS = [
    # назва, штрихкод, одиниця, категорія, інгредієнт, кількість, днів до строку
    ("Молоко 2,5 %", "4820000000017", "ml", "Dairy", "Milk", 1000, 2),
    ("Яйця С1", "4820000000024", "pcs", "Eggs", "Eggs", 10, 6),
    ("Помідори чері", "4820000000031", "g", "Vegetables", "Tomatoes", 500, 12),
    ("Йогурт", "4820000000048", "g", "Dairy", None, 300, -1),
]


class Client:
    def __init__(self, base_url: str, pause: bool):
        self.base_url = base_url
        self.pause = pause
        self.headers = {}

    def step(self, title: str) -> None:
        if self.pause:
            input("\nНатисніть Enter, щоб продовжити...")
        print(f"\n=== {title} ===")

    def call(self, method, path, body=None, expected=200, quiet=False):
        """Надсилає запит і перевіряє код відповіді."""
        payload = None if body is None else json.dumps(body).encode()
        headers = {"Content-Type": "application/json", **self.headers}
        request = Request(
            self.base_url + path, data=payload, method=method, headers=headers
        )
        try:
            with urlopen(request, timeout=30) as response:
                status, raw = response.status, response.read()
        except HTTPError as error:
            status, raw = error.code, error.read()
        if not quiet or status != expected:
            print(f"> {method} {path}\n< {status}")
        answer = json.loads(raw) if raw else None
        if status != expected:
            print(answer)
            sys.exit(f"Очікувався код {expected}, отримано {status}")
        if status >= 400:
            print(f"  {answer['detail']}")
        return answer

    def login(self, email: str, password: str) -> dict:
        account = {"email": email, "password": password}
        token = self.call("POST", "/auth/login", account, quiet=True)["access_token"]
        return {"Authorization": f"Bearer {token}"}


class Scenario:
    def __init__(self, client: Client, admin_email: str, admin_password: str):
        self.client = client
        self.admin_account = (admin_email, admin_password)
        run_id = secrets.token_hex(3)
        self.user_account = (f"demo-{run_id}@example.com", "demo-password")
        self.serial = f"ESP32-{run_id}"
        self.message = 0

    def act_as(self, headers: dict) -> None:
        self.client.headers = headers

    def run(self) -> None:
        self.prepare()
        self.show_first_priorities()
        self.overheat()
        self.open_door()
        self.lose_connection()
        self.change_weight()
        self.show_expired()
        self.suggest_recipes()
        self.show_statistics()
        self.change_settings()
        self.manage_users()
        self.transfer_data()
        self.restore_backup()
        print("\nУсі відповіді сервера збігаються з очікуваними.")

    # ------------------------------------------------ підготовка даних

    def prepare(self) -> None:
        client = self.client
        client.step("1. Підготовка: користувач, холодильник, пристрій, продукти")
        email, password = self.user_account
        account = {"email": email, "password": password}
        client.call("POST", "/auth/register", account, 201)
        self.user = client.login(email, password)
        self.act_as(self.user)
        fridge = client.call("POST", "/refrigerators", {"name": "Кухня"}, 201)
        self.base = f"/refrigerators/{fridge['id']}"
        shelf = {"position": 1, "name": "Верхня"}
        self.shelf = client.call("POST", f"{self.base}/shelves", shelf, 201)["id"]
        serial = {"serial_number": self.serial}
        device = client.call("POST", f"{self.base}/device", serial, 201)
        self.device = {"X-Device-Key": device["device_key"]}
        self.batches = {row[0]: self.add_batch(*row) for row in PRODUCTS}
        print("Партії додано:", ", ".join(self.batches))

    def add_batch(self, name, barcode, unit, category, ingredient, quantity, days):
        call = self.client.call
        found = call("GET", f"/products?barcode={barcode}", quiet=True)
        if not found:
            items = call("GET", "/ingredients", quiet=True)
            ids = {item["name_en"]: item["id"] for item in items}
            groups = call("GET", "/categories", quiet=True)
            group = next(item for item in groups if item["name_en"] == category)
            product = {"name": name, "barcode": barcode, "unit": unit}
            product |= {"category_id": group["id"]}
            product |= {"ingredient_id": ids.get(ingredient)}
            found = [call("POST", "/products", product, 201, quiet=True)]
        batch = {
            "product_id": found[0]["id"],
            "shelf_id": self.shelf,
            "quantity": quantity,
            "expires_on": str(date.today() + timedelta(days=days)),
            "added_at": (NOW - timedelta(days=1)).isoformat(),
        }
        return call("POST", f"{self.base}/batches", batch, 201, quiet=True)["id"]

    # --------------------------------------------------- бізнес-логіка

    def show_first_priorities(self) -> None:
        self.client.step("2. Пріоритети: враховано лише строк придатності")
        self.print_priorities()

    def overheat(self) -> None:
        self.client.step("3. Правило R-01: дві години при 10 °C")
        samples = [self.reading(m, 4) for m in range(-240, -180, 10)]
        samples += [self.reading(m, 10) for m in range(-180, -50, 10)]
        samples += [self.reading(m, 4) for m in range(-50, -30, 10)]
        self.send(samples)
        self.print_events()
        print("\nПріоритети після перегрівання:")
        self.print_priorities()

    def open_door(self) -> None:
        self.client.step("4. Правило R-02: двері відчинені 4 хвилини")
        self.send([self.reading(m, 4.5, door=True) for m in range(-30, -26)])
        self.send([self.reading(-26, 4.5)])
        self.print_events()

    def lose_connection(self) -> None:
        self.client.step("5. Втрата зв'язку: запізнілі та повторні вимірювання")
        late = [self.reading(m, 4.2) for m in (-25, -23, -24)]
        self.send(late)
        self.send(late)
        self.print_events()

    def change_weight(self) -> None:
        self.client.step("6. Правило R-03: вага змінилася при закритих дверях")
        self.send(
            [self.reading(-20, 4, weight=1800), self.reading(-19, 4, weight=1450)]
        )
        self.print_events()

    def show_expired(self) -> None:
        client = self.client
        client.step("7. Правило R-04: прострочений продукт")
        batch = f"/batches/{self.batches['Йогурт']}"
        print("Стан партії:", client.call("GET", batch)["status"])
        usage = f"{batch}/consumptions"
        client.call("POST", usage, {"quantity": 100}, 409)
        client.call("POST", usage, {"quantity": 300, "kind": "discarded"}, 201)
        for item in client.call("GET", f"{batch}/history"):
            print(f"  {item['old_status']} -> {item['new_status']} ({item['source']})")

    def suggest_recipes(self) -> None:
        self.client.step("8. Рецепти з наявних продуктів")
        for item in self.client.call("GET", f"{self.base}/recipes"):
            print(f"  {item['score']:5.1f}  {item['name']}: {item['steps']}")

    def show_statistics(self) -> None:
        client = self.client
        client.step("9. Статистика за місяць")
        milk = f"/batches/{self.batches['Молоко 2,5 %']}/consumptions"
        client.call("POST", milk, {"quantity": 500}, 201)
        self.print_json(client.call("GET", f"{self.base}/statistics"))

    # ------------------------------------------------- адміністрування

    def change_settings(self) -> None:
        client = self.client
        client.step("10. Адміністратор змінює вагу правила R-01")
        client.call("GET", "/admin/settings", expected=403)
        self.admin = client.login(*self.admin_account)
        self.set_weight(10)
        self.print_priorities()
        self.set_weight(30)
        self.act_as(self.admin)
        client.call("PATCH", "/admin/settings", {"level_soon": 90}, 422)

    def set_weight(self, value: float) -> None:
        self.act_as(self.admin)
        change = {"weight_temperature": value}
        self.client.call("PATCH", "/admin/settings", change)
        print(f"  weight_temperature = {value}")
        self.act_as(self.user)

    def manage_users(self) -> None:
        client = self.client
        client.step("11. Адміністратор блокує користувача")
        self.act_as(self.admin)
        email = self.user_account[0]
        [found] = client.call("GET", f"/admin/users?email={email}")
        url = f"/admin/users/{found['id']}"
        client.call("PATCH", url, {"is_active": False})
        self.act_as(self.user)
        client.call("GET", "/users/me", expected=401)
        self.act_as(self.admin)
        client.call("PATCH", url, {"is_active": True})

    def transfer_data(self) -> None:
        client = self.client
        client.step("12. Експорт та імпорт довідників")
        data = client.call("GET", "/admin/export")
        for name in ("categories", "ingredients", "products", "recipes"):
            print(f"  {name}: {len(data[name])}")
        self.print_json(client.call("POST", "/admin/import", data))

    def restore_backup(self) -> None:
        client = self.client
        client.step("13. Резервна копія та відновлення")
        backup = client.call("POST", "/admin/backups", expected=201)
        print(f"  {backup['name']}, {backup['size']} байтів")
        [found] = client.call("GET", f"/admin/users?email={self.user_account[0]}")
        print("Користувача видалено помилково:")
        client.call("DELETE", f"/admin/users/{found['id']}", expected=204)
        client.call("POST", f"/admin/backups/{backup['name']}/restore")
        print("Після відновлення всі входять знову:")
        client.call("GET", "/users/me", expected=401)
        self.act_as(client.login(*self.user_account))
        print("  Відновлено:", client.call("GET", "/users/me")["email"])
        self.act_as(client.login(*self.admin_account))
        print("Журнал дій адміністраторів:")
        for item in client.call("GET", "/admin/actions?limit=5"):
            print(f"  {item['created_at'][:19]}  {item['action']}")

    # ------------------------------------------------------ допоміжне

    def reading(self, minute, temperature, door=False, weight=None) -> dict:
        self.message += 1
        weights = [] if weight is None else [{"shelf_id": self.shelf}]
        for item in weights:
            item["weight_g"] = weight
        return {
            "message_id": f"m-{self.message}",
            "temperature": temperature,
            "humidity": 60,
            "door_open": door,
            "recorded_at": (NOW + timedelta(minutes=minute)).isoformat(),
            "weights": weights,
        }

    def send(self, readings: list[dict]) -> None:
        self.act_as(self.device)
        result = self.client.call("POST", "/device/readings", {"readings": readings})
        print(f"  прийнято {result['accepted']}, повторних {result['duplicates']}")
        self.act_as(self.user)

    def print_priorities(self) -> None:
        for item in self.client.call("GET", f"{self.base}/priorities"):
            factors = " + ".join(
                f"{factor['rule_code']}: {factor['points']}"
                for factor in item["factors"]
            )
            print(f"  {item['score']:5.1f}  {item['product']:<14} {item['message']}")
            print(f"         {factors or 'порушень немає'}")

    def print_events(self) -> None:
        for item in self.client.call("GET", f"{self.base}/events"):
            print(f"  {item['rule_code']}  {item['message']}")

    @staticmethod
    def print_json(data) -> None:
        print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Демонстрація бізнес-логіки")
    parser.add_argument("--url", default="http://127.0.0.1:8000/api/v1")
    parser.add_argument("--email", default="admin@example.com")
    parser.add_argument("--password", required=True, help="Пароль адміністратора")
    parser.add_argument("--pause", action="store_true", help="Пауза між кроками")
    arguments = parser.parse_args()
    demo = Client(arguments.url, arguments.pause)
    try:
        Scenario(demo, arguments.email, arguments.password).run()
    except URLError as error:
        sys.exit(f"Сервер недоступний: {error.reason}")
