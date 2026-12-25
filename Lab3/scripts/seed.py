"""Початкове наповнення: адміністратор, довідник і каталог рецептів.

Запуск: python -m scripts.seed --email admin@example.com --password <пароль>
"""

import argparse

from sqlalchemy.orm import Session

from app import models
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.repositories import RecipeRepository, Repository

# Навчальні значення: назви, далі (мін. °C, макс. °C, днів) для
# закритої та відкритої упаковки. Адміністратор може їх змінити.
CATEGORIES = [
    ("Молочні продукти", "Dairy", (2, 6, 14), (2, 6, 3)),
    ("М'ясо та птиця", "Meat and poultry", (0, 4, 5), (0, 4, 1)),
    ("Овочі", "Vegetables", (2, 8, 14), (2, 6, 3)),
    ("Яйця", "Eggs", (2, 8, 28), (2, 8, 2)),
    ("Готові страви", "Prepared food", (2, 5, 3), (2, 5, 2)),
]
INGREDIENTS = [
    ("Молоко", "Milk"),
    ("Яйця", "Eggs"),
    ("Сир", "Cheese"),
    ("Помідори", "Tomatoes"),
    ("Огірки", "Cucumbers"),
    ("Куряче філе", "Chicken fillet"),
]
# Назви, кроки двома мовами та склад: інгредієнт, кількість, одиниця.
RECIPES = [
    (
        ("Омлет", "Omelette"),
        "Збийте яйця з молоком, посоліть і смажте під кришкою 5 хвилин.",
        "Whisk the eggs with milk, add salt and fry covered for 5 minutes.",
        [("Milk", 100, "ml"), ("Eggs", 3, "pcs")],
    ),
    (
        ("Омлет із сиром і помідорами", "Omelette with cheese and tomatoes"),
        "Обсмажте помідори, залийте збитими яйцями, посипте сиром.",
        "Fry the tomatoes, pour in the whisked eggs and top with cheese.",
        [("Eggs", 3, "pcs"), ("Cheese", 50, "g"), ("Tomatoes", 150, "g")],
    ),
    (
        ("Овочевий салат", "Vegetable salad"),
        "Наріжте помідори й огірки, посоліть і заправте олією.",
        "Chop the tomatoes and cucumbers, add salt and dress with oil.",
        [("Tomatoes", 200, "g"), ("Cucumbers", 200, "g")],
    ),
    (
        ("Курка в молочному соусі", "Chicken in milk sauce"),
        "Обсмажте філе, залийте молоком і тушкуйте 20 хвилин.",
        "Fry the fillet, pour in the milk and simmer for 20 minutes.",
        [("Chicken fillet", 400, "g"), ("Milk", 200, "ml")],
    ),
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
    seed_recipes(db)


def seed_recipes(db: Session) -> None:
    repository = Repository(db, models.Ingredient, "Інгредієнт")
    ids = {}
    for name_uk, name_en in INGREDIENTS:
        item = repository.find(models.Ingredient.name_en == name_en)
        item = item or repository.create(name_uk=name_uk, name_en=name_en)
        ids[name_en] = item.id

    recipes = RecipeRepository(db)
    for (name_uk, name_en), steps_uk, steps_en, parts in RECIPES:
        if recipes.find(models.Recipe.name_en == name_en) is not None:
            continue
        values = {
            "name_uk": name_uk,
            "name_en": name_en,
            "steps_uk": steps_uk,
            "steps_en": steps_en,
            "ingredients": [
                {"ingredient_id": ids[name], "quantity": quantity, "unit": unit}
                for name, quantity, unit in parts
            ],
        }
        recipes.save(models.Recipe(), values)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Початкове наповнення БД")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    arguments = parser.parse_args()
    Base.metadata.create_all(engine)
    with SessionLocal() as session:
        seed(session, arguments.email, arguments.password)
    print("Базу даних наповнено")
