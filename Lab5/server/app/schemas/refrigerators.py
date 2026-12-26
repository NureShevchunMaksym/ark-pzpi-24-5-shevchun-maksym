"""Схеми холодильників, полиць і пристроїв."""

from datetime import datetime

from pydantic import (
    Field,
)

from .common import Name, RequestModel, ResponseModel


class RefrigeratorIn(RequestModel):
    name: Name


class RefrigeratorOut(ResponseModel):
    id: int
    name: str
    created_at: datetime


class ShelfIn(RequestModel):
    position: int = Field(gt=0, le=20)
    name: Name


class ShelfOut(ResponseModel):
    id: int
    position: int
    name: str


class DeviceIn(RequestModel):
    serial_number: str = Field(min_length=3, max_length=50)


class DeviceOut(ResponseModel):
    id: int
    serial_number: str
    last_seen_at: datetime | None


class DeviceCreated(DeviceOut):
    device_key: str
