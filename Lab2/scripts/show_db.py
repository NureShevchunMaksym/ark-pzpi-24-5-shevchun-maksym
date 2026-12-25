"""Показує останні записи таблиць SQLite (для демонстрації стану БД).

Запуск: python scripts/show_db.py batches consumptions
"""

import sqlite3
import sys

HIDDEN = {"password_hash", "token_hash", "key_hash"}
# У SQLite кількість зберігається цілим числом тисячних часток.
SCALED = {"quantity", "quantity_initial", "quantity_left"}


def display(name: str, value) -> str:
    if name in HIDDEN:
        return "***"
    if name in SCALED:
        return f"{value / 1000:g}"
    return str(value)


def main() -> None:
    # Режим «лише читання» не створює порожній файл, якщо БД ще немає.
    connection = sqlite3.connect("file:fridge.db?mode=ro", uri=True)
    query = "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
    tables = [row[0] for row in connection.execute(query)]
    selected = sys.argv[1:] or tables
    for table in selected:
        if table not in tables:
            sys.exit(f"Таблиці {table} немає. Доступні: {', '.join(tables)}")
        cursor = connection.execute(f"SELECT * FROM {table} ORDER BY id DESC LIMIT 5")
        columns = [column[0] for column in cursor.description]
        print(f"\n--- {table} (останні 5 записів) ---")
        for row in cursor:
            pairs = zip(columns, row)
            print(", ".join(f"{name}={display(name, value)}" for name, value in pairs))
    connection.close()


if __name__ == "__main__":
    main()
