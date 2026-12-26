# Розгортання програмної системи для моніторингу свіжості продуктів у холодильнику

Лабораторна робота № 5: система, готова до роботи. Об'єднує сервер лабораторних
робіт № 2 і № 3 та пристрій лабораторної роботи № 4.

## Що змінилося

- дані зберігаються в PostgreSQL 17;
- усі зовнішні з'єднання захищено HTTPS, пристрій перевіряє сертифікат сервера;
- резервна копія бази створюється щодня, зберігаються сім останніх;
- систему встановлює, запускає та зупиняє один скрипт.

## Структура

```
deploy/      скрипт розгортання system.ps1 і налаштування Caddy
server/      REST API, бізнес-логіка, адміністрування, тести
firmware/    програма пристрою ESP32 і схема для симулятора Wokwi
scripts/     демонстрація розгорнутої системи
```

Звіт у текстовому форматі: `pzpi-24-5-shevchun-maksym-lab5.txt`.

## Розгортання (Windows, PowerShell)

Потрібні Python 3.12 та інтернет. Права адміністратора не потрібні.

```powershell
powershell -ExecutionPolicy Bypass -File deploy\system.ps1 install -AdminPassword <пароль>
```

Скрипт завантажує PostgreSQL і Caddy, звіряє їхні контрольні суми, створює базу,
випадкові паролі, адміністратора `admin@example.com` і сертифікат, після чого
запускає систему. Повторний запуск не змінює наявних даних.

| Команда | Дія |
|---|---|
| `system.ps1 start` | Запустити базу, сервер і HTTPS |
| `system.ps1 status` | Перевірити стан частин і резервні копії |
| `system.ps1 stop` | Зупинити систему |

Після перезавантаження комп'ютера виконайте `start`.
Специфікація API: https://localhost:8443/docs. Браузер попередить про невідомий
центр сертифікації, бо сертифікат видано локально.

Програми, база, паролі, сертифікати, журнали та копії зберігаються в теці
`%LOCALAPPDATA%\FridgeSystem`. Параметри записано у файлі `config.env`:

| Змінна | Призначення |
|---|---|
| `DATABASE_URL` | Адреса бази даних і пароль сервера до неї |
| `BACKUP_DIR`, `DAILY_BACKUPS_KEPT` | Тека копій і кількість щоденних копій |
| `API_PORT`, `HTTPS_PORT` | Внутрішній і зовнішній порти |
| `BIND_ADDRESS` | Адреси, доступні ззовні; типово лише цей комп'ютер |

Для пристрою в локальній мережі додайте її адресу до `BIND_ADDRESS` і
`deploy\Caddyfile`. Копії містять персональні дані, тому захищайте їх як базу.

## Пристрій

Скрипт розгортання записує сертифікат у `firmware\certs\ca.pem`. Він вбудовується
в програму, тому збирайте її після розгортання:

```powershell
pio run
```

Далі відкрийте теку `firmware` у VS Code, виконайте `Wokwi: Start Simulator` і
введіть команди `set`, які виведе `demo_system.py prepare`.

## Демонстрація

```powershell
py scripts\demo_system.py prepare
py scripts\demo_system.py show
py scripts\demo_system.py logic --pause
py scripts\demo_system.py admin --pause
```

## Тести

```powershell
cd server
.venv\Scripts\python -m pip install -r requirements-dev.txt -r requirements-llm.txt
.venv\Scripts\python -m pytest
```

Типово використовується SQLite. Для перевірки на PostgreSQL задайте
`TEST_DATABASE_URL` окремої тестової бази (її дані буде видалено) і `PG_BIN`.
Тести пристрою: `pio test -e native` у теці `firmware`.
