"""Керовані параметри бізнес-логіки: загальні та для окремого холодильника."""

from dataclasses import dataclass
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.core.errors import InvalidDataError
from app.repositories import Repository

Percent = Annotated[float, Field(ge=0, le=100)]


class SystemSettings(BaseModel):
    """Початкові значення відповідають документу Vision & Scope."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    temperature_limit: float = Field(5, ge=-30, le=50, description="R-01, °C")
    temperature_minutes: float = Field(30, gt=0, le=1440, description="R-01, хв")
    door_minutes: float = Field(2, gt=0, le=1440, description="R-02, хв")
    weight_change_g: float = Field(50, gt=0, le=10000, description="R-03, г")
    max_gap_minutes: float = Field(
        15, gt=0, le=1440, description="Найдовша перерва між вимірюваннями, хв"
    )
    weight_expiry: Percent = Field(50, description="Вага R-04 у пріоритеті")
    weight_temperature: Percent = Field(30, description="Вага R-01 у пріоритеті")
    weight_door: Percent = Field(10, description="Вага R-02 у пріоритеті")
    weight_shelf: Percent = Field(10, description="Вага R-03 у пріоритеті")
    level_today: Percent = Field(60, description="Межа рівня «сьогодні»")
    level_soon: Percent = Field(35, description="Межа рівня «2 дні»")
    level_week: Percent = Field(15, description="Межа рівня «тиждень»")

    @model_validator(mode="after")
    def check_levels(self):
        if not self.level_week < self.level_soon < self.level_today:
            raise ValueError("Межі рівнів мають зростати: week < soon < today")
        return self


@dataclass(frozen=True)
class Thresholds:
    """Пороги виявлення подій, чинні для конкретного холодильника."""

    temperature_limit: float
    temperature_minutes: float
    door_minutes: float
    weight_change_g: float


class SettingsService:
    def __init__(self, db: Session):
        self.db = db

    def load(self) -> SystemSettings:
        rows = self.db.scalars(select(models.SystemSetting))
        return SystemSettings(**{row.name: row.value for row in rows})

    def update(self, changes: dict[str, float]) -> SystemSettings:
        """Змінює передані параметри; набір перевіряється як єдине ціле."""
        settings = self.merged(changes)
        self.store(settings)
        self.db.commit()
        return settings

    def merged(self, changes: dict[str, float]) -> SystemSettings:
        try:
            return SystemSettings(**(self.load().model_dump() | changes))
        except ValidationError as error:
            problem = error.errors()[0]
            field = problem["loc"][0] if problem["loc"] else "рівні"
            reason = problem.get("ctx", {}).get("error", problem["msg"])
            raise InvalidDataError(f"Налаштування, {field}: {reason}") from error

    def store(self, settings: SystemSettings) -> None:
        rows = {row.name: row for row in self.db.scalars(select(models.SystemSetting))}
        for name, value in settings.model_dump().items():
            if name in rows:
                rows[name].value = value
            else:
                self.db.add(models.SystemSetting(name=name, value=value))

    def thresholds(self, refrigerator_id: int) -> Thresholds:
        """Власні пороги холодильника мають перевагу над загальними."""
        common = self.load()
        own = self.own_thresholds(refrigerator_id)
        values = {}
        for name in Thresholds.__dataclass_fields__:
            value = getattr(own, name, None)
            values[name] = getattr(common, name) if value is None else value
        return Thresholds(**values)

    def set_thresholds(
        self, refrigerator_id: int, values: dict[str, float | None]
    ) -> Thresholds:
        repository = Repository(self.db, models.RefrigeratorThreshold, "Пороги")
        own = self.own_thresholds(refrigerator_id)
        if own is None:
            repository.create(refrigerator_id=refrigerator_id, **values)
        else:
            repository.update(own, **values)
        return self.thresholds(refrigerator_id)

    def own_thresholds(
        self, refrigerator_id: int
    ) -> models.RefrigeratorThreshold | None:
        return self.db.scalar(
            select(models.RefrigeratorThreshold).where(
                models.RefrigeratorThreshold.refrigerator_id == refrigerator_id
            )
        )
