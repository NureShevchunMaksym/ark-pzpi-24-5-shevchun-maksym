"""Функції роботи з каталогом рецептів."""

from sqlalchemy.orm import Session

from app import models

from .base import Repository


class RecipeRepository(Repository[models.Recipe]):
    def __init__(self, db: Session):
        super().__init__(db, models.Recipe, "Рецепт")

    def save(self, recipe: models.Recipe, values: dict) -> models.Recipe:
        """Записує рецепт разом зі складом в одній транзакції."""
        parts = values.pop("ingredients")
        ingredients = Repository(self.db, models.Ingredient, "Інгредієнт")
        for part in parts:
            ingredients.get(part["ingredient_id"])
        recipe.ingredients.clear()
        self.db.flush()  # старий склад видаляється до запису нового
        recipe.ingredients.extend(models.RecipeIngredient(**part) for part in parts)
        self.db.add(recipe)
        return self.update(recipe, **values)
