"""Схеми запитів і відповідей прикладного програмного інтерфейсу."""

from .batches import BatchIn, BatchOut, BatchUpdate, ConsumptionIn, ConsumptionOut
from .catalog import (
    CategoryIn,
    CategoryOut,
    ProductIn,
    ProductOut,
    StorageRuleIn,
    StorageRuleOut,
)
from .common import BatchStatus, ErrorOut, PackageState
from .device import (
    EventIn,
    EventOut,
    IngestOut,
    ReadingIn,
    ReadingOut,
    ReadingsIn,
    RejectedOut,
    WeightIn,
    WeightOut,
)
from .refrigerators import (
    DeviceCreated,
    DeviceIn,
    DeviceOut,
    RefrigeratorIn,
    RefrigeratorOut,
    ShelfIn,
    ShelfOut,
)
from .users import LoginIn, RegisterIn, TokenOut, UserOut, UserUpdate

__all__ = [
    "BatchStatus",
    "PackageState",
    "ErrorOut",
    "RegisterIn",
    "LoginIn",
    "TokenOut",
    "UserUpdate",
    "UserOut",
    "CategoryIn",
    "StorageRuleIn",
    "StorageRuleOut",
    "CategoryOut",
    "ProductIn",
    "ProductOut",
    "RefrigeratorIn",
    "RefrigeratorOut",
    "ShelfIn",
    "ShelfOut",
    "DeviceIn",
    "DeviceOut",
    "DeviceCreated",
    "BatchIn",
    "BatchUpdate",
    "BatchOut",
    "ConsumptionIn",
    "ConsumptionOut",
    "WeightIn",
    "ReadingIn",
    "ReadingsIn",
    "RejectedOut",
    "IngestOut",
    "WeightOut",
    "ReadingOut",
    "EventIn",
    "EventOut",
]
