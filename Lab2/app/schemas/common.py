"""Спільні типи та базові класи схем."""

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
)

# Десяткові значення зберігаються точно, а клієнтам передаються числом JSON.
Number = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]
Quantity = Annotated[Number, Field(gt=0, max_digits=10, decimal_places=3)]
Temperature = Annotated[Number, Field(ge=-30, le=50, decimal_places=1)]
Name = Annotated[str, Field(min_length=1, max_length=100)]
MessageId = Annotated[str, Field(min_length=1, max_length=36)]

Locale = Literal["uk", "en"]
Unit = Literal["g", "ml", "pcs"]
PackageState = Literal["sealed", "opened"]
BatchStatus = Literal["active", "used", "discarded", "expired"]
RuleCode = Literal["R-01", "R-02", "R-03", "R-04"]


class RequestModel(BaseModel):
    """Невідомі поля відхиляються, щоб помилки клієнта були помітними."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ResponseModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ErrorOut(BaseModel):
    code: str
    detail: str
