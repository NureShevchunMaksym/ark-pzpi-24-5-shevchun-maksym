"""Експорт та імпорт довідників і налаштувань системи.

Записи зіставляються за англійською назвою, а не за номером, тому файл
можна перенести на інший сервер. Імпорт не видаляє відсутні у файлі записи.
"""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app import models
from app.core.errors import ConflictError, InvalidDataError
from app.schemas.admin import (
    CatalogFile,
    CategoryItem,
    ImportOut,
    IngredientItem,
    ProductItem,
    RecipeItem,
    RecipePartItem,
    RuleItem,
)

from .settings import SettingsService


class CatalogTransfer:
    def __init__(self, db: Session):
        self.db = db
        self.settings = SettingsService(db)

    def export(self) -> CatalogFile:
        categories = self._all(models.Category, selectinload(models.Category.rules))
        products = self._all(
            models.Product,
            selectinload(models.Product.category),
            selectinload(models.Product.ingredient),
        )
        recipes = self._all(
            models.Recipe,
            selectinload(models.Recipe.ingredients).joinedload(
                models.RecipeIngredient.ingredient
            ),
        )
        return CatalogFile(
            settings=self.settings.load().model_dump(),
            categories=[
                CategoryItem(
                    name_uk=item.name_uk,
                    name_en=item.name_en,
                    rules=[RuleItem.model_validate(rule) for rule in item.rules],
                )
                for item in categories
            ],
            ingredients=[
                IngredientItem.model_validate(item)
                for item in self._all(models.Ingredient)
            ],
            products=[
                ProductItem(
                    name=item.name,
                    barcode=item.barcode,
                    unit=item.unit,
                    category=item.category.name_en,
                    ingredient=item.ingredient and item.ingredient.name_en,
                )
                for item in products
            ],
            recipes=[
                RecipeItem(
                    name_uk=item.name_uk,
                    name_en=item.name_en,
                    steps_uk=item.steps_uk,
                    steps_en=item.steps_en,
                    ingredients=[
                        RecipePartItem(
                            ingredient=part.ingredient.name_en,
                            quantity=part.quantity,
                            unit=part.unit,
                        )
                        for part in item.ingredients
                    ],
                )
                for item in recipes
            ],
        )

    def load(self, data: CatalogFile) -> ImportOut:
        """Додає та оновлює записи. У разі помилки база не змінюється."""
        try:
            self.settings.store(self.settings.merged(data.settings))
            categories = self._load_categories(data.categories)
            ingredients = self._load_ingredients(data.ingredients)
            self._load_products(data.products, categories, ingredients)
            self._load_recipes(data.recipes, ingredients)
            self.db.commit()
        except IntegrityError as error:
            self.db.rollback()
            raise ConflictError("Імпорт: назви або штрихкоди повторюються") from error
        except InvalidDataError:
            self.db.rollback()
            raise
        return ImportOut(
            categories=len(data.categories),
            ingredients=len(data.ingredients),
            products=len(data.products),
            recipes=len(data.recipes),
        )

    def _load_categories(self, items: list[CategoryItem]) -> dict[str, models.Category]:
        known = self._by_name(models.Category)
        for item in items:
            category = self._put(models.Category, known, item.name_en)
            category.name_uk = item.name_uk
            rules = {rule.package_state: rule for rule in category.rules}
            for data in item.rules:
                rule = rules.get(data.package_state)
                if rule is None:
                    category.rules.append(models.StorageRule(**data.model_dump()))
                else:
                    self._assign(rule, data.model_dump())
        self.db.flush()
        return known

    def _load_ingredients(
        self, items: list[IngredientItem]
    ) -> dict[str, models.Ingredient]:
        known = self._by_name(models.Ingredient)
        for item in items:
            self._put(models.Ingredient, known, item.name_en).name_uk = item.name_uk
        self.db.flush()
        return known

    def _load_products(
        self,
        items: list[ProductItem],
        categories: dict[str, models.Category],
        ingredients: dict[str, models.Ingredient],
    ) -> None:
        products = self._all(models.Product)
        by_barcode = {item.barcode: item for item in products if item.barcode}
        by_name = {item.name: item for item in products if not item.barcode}
        for item in items:
            known = by_barcode if item.barcode else by_name
            key = item.barcode or item.name
            if key not in known:
                known[key] = models.Product(barcode=item.barcode)
                self.db.add(known[key])
            product = known[key]
            product.name = item.name
            product.unit = item.unit
            product.category = self._find(categories, item.category)
            product.ingredient = (
                self._find(ingredients, item.ingredient) if item.ingredient else None
            )
        self.db.flush()

    def _load_recipes(
        self, items: list[RecipeItem], ingredients: dict[str, models.Ingredient]
    ) -> None:
        known = self._by_name(models.Recipe)
        for item in items:
            recipe = self._put(models.Recipe, known, item.name_en)
            self._assign(recipe, item.model_dump(exclude={"ingredients"}))
            recipe.ingredients.clear()
            self.db.flush()  # старий склад видаляється до запису нового
            recipe.ingredients.extend(
                models.RecipeIngredient(
                    ingredient=self._find(ingredients, part.ingredient),
                    quantity=part.quantity,
                    unit=part.unit,
                )
                for part in item.ingredients
            )

    def _all(self, model, *options) -> list:
        return list(self.db.scalars(select(model).options(*options).order_by(model.id)))

    def _by_name(self, model) -> dict:
        return {item.name_en: item for item in self._all(model)}

    def _put(self, model, known: dict, name_en: str):
        """Повертає наявний запис або додає новий."""
        if name_en not in known:
            known[name_en] = model(name_en=name_en)
            self.db.add(known[name_en])
        return known[name_en]

    @staticmethod
    def _find(known: dict, name_en: str):
        if name_en not in known:
            raise InvalidDataError(f"Імпорт: невідома назва «{name_en}»")
        return known[name_en]

    @staticmethod
    def _assign(entity, values: dict) -> None:
        for field, value in values.items():
            setattr(entity, field, value)
