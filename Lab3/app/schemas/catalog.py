"""Схеми довідника продуктів."""

from pydantic import (
    Field,
    model_validator,
)

from .common import (
    Name,
    Number,
    PackageState,
    RequestModel,
    ResponseModel,
    Temperature,
    Unit,
)


class CategoryIn(RequestModel):
    name_uk: Name
    name_en: Name


class StorageRuleIn(RequestModel):
    min_temperature: Temperature
    max_temperature: Temperature
    shelf_life_days: int = Field(gt=0, le=3650)

    @model_validator(mode="after")
    def check_range(self):
        if self.min_temperature > self.max_temperature:
            raise ValueError("Мінімальна температура перевищує максимальну")
        return self


class StorageRuleOut(ResponseModel):
    package_state: PackageState
    min_temperature: Number
    max_temperature: Number
    shelf_life_days: int


class CategoryOut(ResponseModel):
    id: int
    name_uk: str
    name_en: str
    rules: list[StorageRuleOut]


class IngredientIn(RequestModel):
    name_uk: Name
    name_en: Name


class IngredientOut(ResponseModel):
    id: int
    name_uk: str
    name_en: str


class ProductIn(RequestModel):
    category_id: int
    ingredient_id: int | None = None
    name: str = Field(min_length=1, max_length=200)
    barcode: str | None = Field(default=None, pattern=r"^(\d{8}|\d{12,14})$")
    unit: Unit


class ProductOut(ResponseModel):
    id: int
    category_id: int
    ingredient_id: int | None
    name: str
    barcode: str | None
    unit: Unit
