"""Схеми каталогу рецептів."""

from pydantic import Field

from .catalog import IngredientOut
from .common import Name, Number, Quantity, RequestModel, ResponseModel, Unit


class RecipePartIn(RequestModel):
    ingredient_id: int
    quantity: Quantity
    unit: Unit


class RecipeIn(RequestModel):
    name_uk: Name
    name_en: Name
    steps_uk: str = Field(min_length=1, max_length=5000)
    steps_en: str = Field(min_length=1, max_length=5000)
    ingredients: list[RecipePartIn] = Field(min_length=1, max_length=50)


class RecipePartOut(ResponseModel):
    ingredient: IngredientOut
    quantity: Number
    unit: Unit


class RecipeOut(ResponseModel):
    id: int
    name_uk: str
    name_en: str
    steps_uk: str
    steps_en: str
    ingredients: list[RecipePartOut]
