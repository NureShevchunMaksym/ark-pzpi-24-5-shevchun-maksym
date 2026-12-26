"""Демонстрація розгорнутої системи: користувач, пристрій, адміністратор.

py scripts/demo_system.py prepare   створити холодильник і вивести команди
                                    налаштування пристрою
py scripts/demo_system.py show      показати дані, отримані від пристрою
py scripts/demo_system.py logic     перевірити облік, рецепти та статистику
py scripts/demo_system.py admin     перевірити функції адміністрування

Усі запити передаються через HTTPS із перевіркою сертифіката сервера.
Використовує лише стандартну бібліотеку.
"""

import argparse
import getpass
import json
import secrets
import ssl
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ACCOUNT_FILE = Path(__file__).with_name("demo_account.json")
CERTIFICATE = Path(__file__).parents[1] / "firmware" / "certs" / "ca.pem"
# Строки придатності відраховуються від київської дати (різниця літнього
# часу для демонстрації неважлива).
TODAY = datetime.now(timezone(timedelta(hours=2))).date()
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
    ("Йогурт", "4820000000048", "g", "Dairy", None, 300, -1),
]


class Client:
    """Надсилає запити й перевіряє, що код відповіді очікуваний."""

    def __init__(self, base_url: str, certificate: Path):
        self.base_url = base_url
        self.context = ssl.create_default_context(cafile=str(certificate))
        self.headers = {}

    def call(self, method, path, body=None, expected=200, quiet=True):
        payload = None if body is None else json.dumps(body).encode()
        headers = {"Content-Type": "application/json", **self.headers}
        request = Request(
            self.base_url + path, data=payload, method=method, headers=headers
        )
        try:
            with urlopen(request, timeout=60, context=self.context) as response:
                status, raw = response.status, response.read()
        except HTTPError as error:
            status, raw = error.code, error.read()
        answer = json.loads(raw) if raw else None
        if status != expected:
            sys.exit(f"{method} {path}: отримано код {status}, {answer}")
        if not quiet:
            print(f"  {method} {path} -> {status}")
            if status >= 400:
                print(f"    {answer['detail']}")
        return answer

    def login(self, account: dict) -> None:
        self.headers = {}
        token = self.call("POST", "/auth/login", account)["access_token"]
        self.headers = {"Authorization": f"Bearer {token}"}


class Demo:
    def __init__(self, client: Client, pause: bool):
        self.client = client
        self.pause = pause
        self.first_step = True

    def step(self, title: str) -> None:
        if self.pause and not self.first_step:
            input("\nНатисніть Enter, щоб продовжити...")
        self.first_step = False
        print(f"\n=== {title} ===")

    def open_account(self) -> None:
        if not ACCOUNT_FILE.exists():
            sys.exit("Спочатку виконайте: py scripts/demo_system.py prepare")
        saved = json.loads(ACCOUNT_FILE.read_text())
        self.user, self.base = saved["user"], saved["base"]
        self.client.login(self.user)

    # ----------------------------------------------------------- підготовка

    def prepare(self) -> None:
        call = self.client.call
        run_id = secrets.token_hex(3)
        user = {
            "email": f"user-{run_id}@example.com",
            "password": secrets.token_hex(8),
        }
        call("POST", "/auth/register", user, 201)
        self.client.login(user)
        fridge = call("POST", "/refrigerators", {"name": "Кухня"}, 201)
        base = f"/refrigerators/{fridge['id']}"
        shelf = call("POST", f"{base}/shelves", {"position": 1, "name": "Верхня"}, 201)
        serial = {"serial_number": f"ESP32-{run_id}"}
        device = call("POST", f"{base}/device", serial, 201)
        call("PUT", f"{base}/thresholds", THRESHOLDS)
        for row in PRODUCTS:
            self.add_batch(base, shelf["id"], *row)
        ACCOUNT_FILE.write_text(json.dumps({"user": user, "base": base}))
        print("Холодильник створено. Команди для пристрою:\n")
        print(f"set device_key {device['device_key']}")
        print(f"set shelf_id {shelf['id']}")
        print("set report_seconds 10")
        print(f"set temp_minutes {THRESHOLDS['temperature_minutes']}")
        print(f"set door_minutes {THRESHOLDS['door_minutes']}")

    def add_batch(self, base, shelf_id, *row) -> None:
        name, barcode, unit, category, ingredient, quantity, days = row
        call = self.client.call
        found = call("GET", f"/products?barcode={barcode}")
        if not found:
            categories = {c["name_en"]: c["id"] for c in call("GET", "/categories")}
            ingredients = {i["name_en"]: i["id"] for i in call("GET", "/ingredients")}
            product = {
                "name": name,
                "barcode": barcode,
                "unit": unit,
                "category_id": categories[category],
                "ingredient_id": ingredients.get(ingredient),
            }
            found = [call("POST", "/products", product, 201)]
        batch = {
            "product_id": found[0]["id"],
            "shelf_id": shelf_id,
            "quantity": quantity,
            "expires_on": str(TODAY + timedelta(days=days)),
            "added_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
        }
        call("POST", f"{base}/batches", batch, 201)

    # -------------------------------------------------------- дані пристрою

    def show(self) -> None:
        self.open_account()
        self.step("Останні вимірювання")
        for item in self.client.call("GET", f"{self.base}/readings?limit=5"):
            weight = ", ".join(f"{w['weight_g']:.0f} г" for w in item["weights"])
            door = "відчинені" if item["door_open"] else "зачинені"
            print(
                f"  {item['recorded_at'][11:19]} UTC  {item['temperature']:.1f} °C  "
                f"{item['humidity']:.0f} %  двері {door}  {weight or 'вага невідома'}"
            )
        print("\n=== Події ===")
        for item in self.client.call("GET", f"{self.base}/events"):
            source = "пристрій" if item["source"] == "device" else "сервер"
            print(f"  {item['rule_code']}  {item['message']} ({source})")
        print("\n=== Пріоритети ===")
        self.print_priorities()

    def print_priorities(self) -> None:
        for item in self.client.call("GET", f"{self.base}/priorities"):
            print(f"  {item['score']:5.1f}  {item['product']:<14} {item['message']}")

    # -------------------------------------------------------- бізнес-логіка

    def logic(self) -> None:
        self.open_account()
        call = self.client.call
        batches = {
            item["product"]: item["batch_id"]
            for item in call("GET", f"{self.base}/priorities")
        }

        self.step("1. Прострочений йогурт: використати не можна, лише списати")
        usage = f"/batches/{batches['Йогурт']}/consumptions"
        call("POST", usage, {"quantity": 100}, 409, quiet=False)
        discarded = {"quantity": 300, "kind": "discarded"}
        call("POST", usage, discarded, 201, quiet=False)
        for item in call("GET", f"/batches/{batches['Йогурт']}/history"):
            print(f"  {item['old_status']} -> {item['new_status']} ({item['source']})")

        self.step("2. Використано 500 мл молока")
        milk = f"/batches/{batches['Молоко 2,5 %']}"
        call("POST", f"{milk}/consumptions", {"quantity": 500}, 201, quiet=False)
        print(f"  Залишок: {float(call('GET', milk)['quantity_left']):g} мл")

        self.step("3. Рецепти з наявних продуктів")
        for item in call("GET", f"{self.base}/recipes"):
            print(f"  {item['score']:5.1f}  {item['name']}: {item['steps']}")

        self.step("4. Статистика за місяць")
        statistics = call("GET", f"{self.base}/statistics")
        print(json.dumps(statistics, ensure_ascii=False, indent=2))

    # ------------------------------------------------------ адміністрування

    def admin(self, account: dict) -> None:
        self.open_account()
        call = self.client.call

        self.step("1. Доступ лише для адміністратора")
        call("GET", "/admin/settings", expected=403, quiet=False)

        self.step("2. Зміна бізнес-логіки: вага строку придатності 50 -> 90")
        print("Пріоритети до зміни:")
        self.print_priorities()
        self.set_expiry_weight(account, 90)
        print("Пріоритети після зміни:")
        self.print_priorities()
        self.set_expiry_weight(account, 50)

        self.step("3. Блокування користувача")
        self.client.login(account)
        user_url = self.find_user()
        call("PATCH", user_url, {"is_active": False}, quiet=False)
        call("POST", "/auth/login", self.user, 403, quiet=False)
        call("PATCH", user_url, {"is_active": True}, quiet=False)

        self.step("4. Експорт та імпорт довідників")
        catalog = call("GET", "/admin/export", quiet=False)
        for name in ("categories", "ingredients", "products", "recipes"):
            print(f"    {name}: {len(catalog[name])}")
        call("POST", "/admin/import", catalog, quiet=False)

        self.step("5. Резервні копії PostgreSQL")
        copy = call("POST", "/admin/backups", expected=201, quiet=False)
        for item in call("GET", "/admin/backups")[:3]:
            print(f"    {item['name']}  {item['size']} байтів")
        print("  Користувача помилково видалено:")
        call("DELETE", user_url, expected=204, quiet=False)
        print("  Відновлення бази:")
        call("POST", f"/admin/backups/{copy['name']}/restore", quiet=False)
        self.client.login(self.user)
        print("  Користувач знову входить:", call("GET", "/users/me")["email"])

        self.step("6. Журнал дій адміністраторів")
        self.client.login(account)
        for item in call("GET", "/admin/actions?limit=6"):
            print(f"  {item['created_at'][:19]}  {item['action']}")
        print("\nУсі відповіді сервера збігаються з очікуваними.")

    def set_expiry_weight(self, account: dict, value: float) -> None:
        self.client.login(account)
        change = {"weight_expiry": value}
        self.client.call("PATCH", "/admin/settings", change, quiet=False)
        self.client.login(self.user)

    def find_user(self) -> str:
        [found] = self.client.call("GET", f"/admin/users?email={self.user['email']}")
        return f"/admin/users/{found['id']}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Демонстрація системи")
    parser.add_argument("command", choices=["prepare", "show", "logic", "admin"])
    parser.add_argument("--url", default="https://localhost:8443/api/v1")
    parser.add_argument("--ca", type=Path, default=CERTIFICATE)
    parser.add_argument("--email", default="admin@example.com")
    parser.add_argument("--password", help="Пароль адміністратора")
    parser.add_argument("--pause", action="store_true", help="Пауза між кроками")
    arguments = parser.parse_args()
    if not arguments.ca.exists():
        sys.exit("Немає сертифіката: спочатку виконайте deploy/system.ps1 install")
    demo = Demo(Client(arguments.url, arguments.ca), arguments.pause)
    try:
        if arguments.command == "admin":
            password = arguments.password or getpass.getpass("Пароль адміністратора: ")
            demo.admin({"email": arguments.email, "password": password})
        else:
            getattr(demo, arguments.command)()
    except URLError as error:
        sys.exit(f"Сервер недоступний: {error.reason}")


if __name__ == "__main__":
    main()
