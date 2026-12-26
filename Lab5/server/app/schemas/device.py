"""Схеми даних пристрою."""

from datetime import datetime
from decimal import Decimal

from pydantic import (
    AwareDatetime,
    BaseModel,
    Field,
    model_validator,
)

from .common import MessageId, Number, RequestModel, ResponseModel, RuleCode


class WeightIn(RequestModel):
    shelf_id: int
    weight_g: Decimal


class ReadingIn(RequestModel):
    """Фізичні межі перевіряє сервер окремо для кожного вимірювання."""

    message_id: MessageId
    temperature: Decimal
    humidity: Decimal
    door_open: bool
    sensor_ok: bool = True
    recorded_at: AwareDatetime
    weights: list[WeightIn] = Field(default=[], max_length=20)


class ReadingsIn(RequestModel):
    readings: list[ReadingIn] = Field(min_length=1, max_length=500)


class RejectedOut(BaseModel):
    message_id: str
    reason: str


class IngestOut(BaseModel):
    accepted: int
    duplicates: int
    rejected: list[RejectedOut]


class WeightOut(ResponseModel):
    shelf_id: int
    weight_g: Number


class ReadingOut(ResponseModel):
    id: int
    temperature: Number
    humidity: Number
    door_open: bool
    sensor_ok: bool
    recorded_at: datetime
    received_at: datetime
    weights: list[WeightOut]


class EventIn(RequestModel):
    message_id: MessageId
    rule_code: RuleCode
    started_at: AwareDatetime
    ended_at: AwareDatetime | None = None
    shelf_id: int | None = None
    value: Decimal | None = Field(
        default=None,
        ge=-100000,
        le=100000,
        description="R-01 - °C, R-02 - хвилини, R-03 - зміна ваги в грамах",
    )

    @model_validator(mode="after")
    def check_period(self):
        if self.ended_at is not None and self.ended_at < self.started_at:
            raise ValueError("Подія не може завершитися раніше, ніж почалася")
        return self


class EventOut(ResponseModel):
    id: int
    rule_code: RuleCode
    source: str
    message: str
    value: Number | None
    shelf_id: int | None
    batch_id: int | None
    started_at: datetime
    ended_at: datetime | None
    received_at: datetime
