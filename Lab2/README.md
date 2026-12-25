# Серверна частина програмної системи для моніторингу свіжості продуктів у холодильнику

Лабораторна робота № 2: база даних і прикладний програмний інтерфейс (REST API).

## Технології

Python 3.12, FastAPI, SQLAlchemy 2 (ORM), Pydantic 2, SQLite, pytest.
Іншу СКБД можна задати змінною середовища `DATABASE_URL`.

## Структура

```
app/
  api/            маршрути REST /api/v1, автентифікація та права доступу
  core/           помилки прикладного рівня, хешування паролів і ключів
  db/             підключення до бази даних, типи стовпців
  models/         ORM-моделі (13 таблиць)
  repositories/   функції роботи з базою даних
  schemas/        формати запитів і відповідей
scripts/          початкове наповнення, демонстраційний клієнт, перегляд БД
tests/            автоматизовані тести
```

Звіт у текстовому форматі: `pzpi-24-5-shevchun-maksym-lab2.txt`.

## Запуск (Windows, PowerShell)

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m scripts.seed --email admin@example.com --password <пароль>
.venv\Scripts\python -m uvicorn app.main:app
```

Інтерактивна специфікація API: http://127.0.0.1:8000/docs

## Перевірка

```powershell
.venv\Scripts\python -m pytest
.venv\Scripts\python scripts\demo_client.py --pause
.venv\Scripts\python scripts\show_db.py batches consumptions
```

`demo_client.py` імітує мобільний застосунок і пристрій ESP32, тому потребує
запущеного сервера в іншому вікні.
