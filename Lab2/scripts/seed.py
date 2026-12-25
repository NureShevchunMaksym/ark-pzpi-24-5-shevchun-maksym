"""Початкове наповнення: адміністратор, категорії та правила зберігання.

Запуск: python -m scripts.seed --email admin@example.com --password <пароль>
"""

import argparse

from sqlalchemy.orm import Session

from app import models
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.repositories import Repository

# Навчальні значення: назви, далі (мін. °C, макс. °C, днів) для
# закритої та відкритої упаковки. Адміністратор може їх змінити.
CATEGORIES = [
    ("Молочні продукти", "Dairy", (2, 6, 14), (2, 6, 3)),
    ("М'ясо та птиця", "Meat and poultry", (0, 4, 5), (0, 4, 1)),
    ("Овочі", "Vegetables", (2, 8, 14), (2, 6, 3)),
    ("Готові страви", "Prepared food", (2, 5, 3), (2, 5, 2)),
]


def seed(db: Session, email: str, password: str) -> None:
    """Додає лише відсутні записи, тому повторний запуск безпечний."""
    users = Repository(db, models.User, "Користувач")
    if users.find(models.User.email == email.lower()) is None:
        users.create(
            email=email.lower(), password_hash=hash_password(password), role="admin"
        )

    categories = Repository(db, models.Category, "Категорія")
    for name_uk, name_en, sealed, opened in CATEGORIES:
        if categories.find(models.Category.name_en == name_en) is not None:
            continue
        rules = [
            models.StorageRule(
                package_state=state,
                min_temperature=low,
                max_temperature=high,
                shelf_life_days=days,
            )
            for state, (low, high, days) in (("sealed", sealed), ("opened", opened))
        ]
        categories.create(name_uk=name_uk, name_en=name_en, rules=rules)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Початкове наповнення БД")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    arguments = parser.parse_args()
    Base.metadata.create_all(engine)
    with SessionLocal() as session:
        seed(session, arguments.email, arguments.password)
    print("Базу даних наповнено")
