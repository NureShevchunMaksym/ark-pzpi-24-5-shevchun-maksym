"""Приймання даних від пристрою ESP32."""

from fastapi import APIRouter, Response
from sqlalchemy import select

from app import models, schemas
from app.api.deps import CurrentDevice, Db
from app.db.base import utc_now
from app.repositories import TelemetryRepository

router = APIRouter(prefix="/device", tags=["Пристрій"])


def find_problem(reading: schemas.ReadingIn, shelf_ids: set[int]) -> str | None:
    """Повертає причину відхилення вимірювання або None."""
    if not -30 <= reading.temperature <= 50:
        return "Температура поза межами від -30 до +50 °C"
    if not 0 <= reading.humidity <= 100:
        return "Вологість поза межами від 0 до 100 %"
    if any(weight.weight_g < 0 for weight in reading.weights):
        return "Вага не може бути від'ємною"
    used = [weight.shelf_id for weight in reading.weights]
    if len(used) != len(set(used)):
        return "Полицю вказано кілька разів"
    if not shelf_ids.issuperset(used):
        return "Полиця не належить холодильнику пристрою"
    return None


@router.post(
    "/readings",
    response_model=schemas.IngestOut,
    summary="Передати пакет вимірювань",
)
def add_readings(data: schemas.ReadingsIn, device: CurrentDevice, db: Db):
    """Неправильне вимірювання відхиляється окремо й не блокує буфер."""
    shelf_ids = set(
        db.scalars(
            select(models.Shelf.id).where(
                models.Shelf.refrigerator_id == device.refrigerator_id
            )
        )
    )
    repository = TelemetryRepository(db)
    result = schemas.IngestOut(accepted=0, duplicates=0, rejected=[])
    for item in data.readings:
        problem = find_problem(item, shelf_ids)
        if problem is not None:
            result.rejected.append(
                schemas.RejectedOut(message_id=item.message_id, reason=problem)
            )
            continue
        reading = models.Reading(
            device_id=device.id,
            **item.model_dump(exclude={"weights"}),
            weights=[models.WeightReading(**w.model_dump()) for w in item.weights],
        )
        if repository.add_once(reading):
            result.accepted += 1
        else:
            result.duplicates += 1
    repository.finish(device, utc_now())
    return result


@router.post(
    "/events",
    status_code=204,
    summary="Передати подію порушення умов зберігання",
)
def add_event(data: schemas.EventIn, device: CurrentDevice, db: Db):
    """Повторне передавання тієї самої події не створює дублікат."""
    repository = TelemetryRepository(db)
    repository.add_once(models.StorageEvent(device_id=device.id, **data.model_dump()))
    repository.finish(device, utc_now())
    return Response(status_code=204)
