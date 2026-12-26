"""Схеми партій та обліку використання."""

from datetime import date, datetime
from typing import Literal

from pydantic import (
    AwareDatetime,
    Field,
)

from .common import (
    BatchStatus,
    Number,
    PastDatetime,
    Quantity,
    RequestModel,
    ResponseModel,
)


class BatchIn(RequestModel):
    product_id: int
    shelf_id: int | None = None
    quantity: Quantity
    expires_on: date | None = Field(
        default=None, description="Без значення - за правилом зберігання категорії"
    )
    opened_at: AwareDatetime | None = None
    added_at: PastDatetime | None = Field(
        default=None, description="Коли продукт поклали в холодильник"
    )


class BatchUpdate(RequestModel):
    """Часткове оновлення: змінюються лише передані поля."""

    shelf_id: int | None = None
    expires_on: date = None
    opened_at: AwareDatetime | None = None


class BatchOut(ResponseModel):
    id: int
    refrigerator_id: int
    product_id: int
    shelf_id: int | None
    quantity_initial: Number
    quantity_left: Number
    expires_on: date
    opened_at: datetime | None
    status: BatchStatus
    added_at: datetime


class StatusChangeOut(ResponseModel):
    old_status: BatchStatus
    new_status: BatchStatus
    source: str
    changed_at: datetime


class ConsumptionIn(RequestModel):
    quantity: Quantity
    kind: Literal["used", "discarded"] = "used"


class ConsumptionOut(ResponseModel):
    id: int
    batch_id: int
    quantity: Number
    kind: str
    created_at: datetime
