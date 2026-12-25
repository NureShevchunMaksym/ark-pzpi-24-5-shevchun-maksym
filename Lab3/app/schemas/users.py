"""Схеми користувачів і входу."""

from datetime import datetime
from typing import Literal

from pydantic import (
    BaseModel,
    EmailStr,
    Field,
)

from .common import Locale, RequestModel, ResponseModel, Timezone, Units


class RegisterIn(RequestModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    locale: Locale = "uk"
    timezone: Timezone = "Europe/Kyiv"
    units: Units = "metric"


class LoginIn(RequestModel):
    email: EmailStr
    password: str = Field(max_length=128)


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_at: datetime


class UserUpdate(RequestModel):
    """Часткове оновлення: змінюються лише передані поля."""

    locale: Locale = None
    timezone: Timezone = None
    units: Units = None


class UserOut(ResponseModel):
    id: int
    email: str
    role: str
    locale: str
    timezone: str
    units: str
    is_active: bool
    created_at: datetime
