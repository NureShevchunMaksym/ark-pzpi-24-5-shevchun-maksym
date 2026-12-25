"""Схеми функцій адміністрування та файлу обміну довідниками."""

from datetime import datetime
from typing import Literal

from pydantic import ConfigDict, Field

from .catalog import IngredientIn, StorageRuleIn
from .common import Name, PackageState, Quantity, RequestModel, ResponseModel, Unit


class UserAdminUpdate(RequestModel):
    role: Literal["user", "admin"] = None
    is_active: bool = None


class AdminActionOut(ResponseModel):
    id: int
    user_id: int | None
    action: str
    created_at: datetime


class BackupOut(ResponseModel):
    name: str
    size: int
    created_at: datetime


class RestoreOut(ResponseModel):
    restored: str
    previous_state: str = Field(description="Копія стану до відновлення")


class RuleItem(StorageRuleIn):
    model_config = ConfigDict(from_attributes=True)

    package_state: PackageState


class CategoryItem(RequestModel):
    name_uk: Name
    name_en: Name
    rules: list[RuleItem] = Field(default=[], max_length=2)


class IngredientItem(IngredientIn):
    model_config = ConfigDict(from_attributes=True)


class ProductItem(RequestModel):
    name: str = Field(min_length=1, max_length=200)
    barcode: str | None = Field(default=None, pattern=r"^(\d{8}|\d{12,14})$")
    unit: Unit
    category: Name
    ingredient: Name | None = None


class RecipePartItem(RequestModel):
    ingredient: Name
    quantity: Quantity
    unit: Unit


class RecipeItem(RequestModel):
    name_uk: Name
    name_en: Name
    steps_uk: str = Field(min_length=1, max_length=5000)
    steps_en: str = Field(min_length=1, max_length=5000)
    ingredients: list[RecipePartItem] = Field(min_length=1, max_length=50)


class CatalogFile(RequestModel):
    version: Literal[1] = 1
    settings: dict[str, float] = {}
    categories: list[CategoryItem] = []
    ingredients: list[IngredientItem] = []
    products: list[ProductItem] = []
    recipes: list[RecipeItem] = []


class ImportOut(ResponseModel):
    """Кількість оброблених записів."""

    categories: int
    ingredients: int
    products: int
    recipes: int
