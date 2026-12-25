"""Схеми результатів бізнес-логіки."""

from datetime import date, datetime
from typing import Literal

from pydantic import Field

from .common import Number, RequestModel, ResponseModel, RuleCode, Unit


class ThresholdsIn(RequestModel):
    """Значення null повертає загальний поріг системи."""

    temperature_limit: float | None = Field(default=None, ge=-30, le=50)
    temperature_minutes: float | None = Field(default=None, gt=0, le=1440)
    door_minutes: float | None = Field(default=None, gt=0, le=1440)
    weight_change_g: float | None = Field(default=None, gt=0, le=10000)


class ThresholdsOut(ResponseModel):
    temperature_limit: float
    temperature_minutes: float
    door_minutes: float
    weight_change_g: float


class FactorOut(ResponseModel):
    rule_code: RuleCode
    weight: float
    severity: float
    points: float


class PriorityOut(ResponseModel):
    batch_id: int
    product: str
    quantity_left: Number
    unit: Unit
    expires_on: date
    days_left: int
    score: float
    level: Literal["expired", "today", "soon", "week", "normal"]
    message: str
    factors: list[FactorOut]


class SuggestedIngredientOut(ResponseModel):
    name: str
    quantity: Number | None
    unit: Unit | None


class SuggestionOut(ResponseModel):
    source: Literal["catalog", "llm"]
    name: str
    steps: str
    score: float
    ingredients: list[SuggestedIngredientOut]


class TemperatureOut(ResponseModel):
    minimum: float
    maximum: float
    average: float | None
    excess_degree_hours: float


class StatisticsOut(ResponseModel):
    since: datetime
    until: datetime
    temperature: TemperatureOut | None
    events: dict[RuleCode, int]
    used_batches: float
    discarded_batches: float
    waste_percent: float | None
