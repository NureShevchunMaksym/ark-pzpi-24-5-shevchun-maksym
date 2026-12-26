"""Приймання даних від пристрою ESP32."""

from datetime import datetime, timedelta

from fastapi import APIRouter, Response
from sqlalchemy import select

from app import models, schemas
from app.api.deps import CurrentDevice, Db, shelf_of
from app.db.base import utc_now
from app.repositories import TelemetryRepository
from app.services.monitoring import EventMonitor

CLOCK_TOLERANCE = timedelta(minutes=5)

router = APIRouter(prefix="/device", tags=["Пристрій"])


def find_problem(
    reading: schemas.ReadingIn, shelf_ids: set[int], now: datetime
) -> str | None:
    """Повертає причину відхилення вимірювання або None."""
    if not -30 <= reading.temperature <= 50:
        return "Температура поза межами від -30 до +50 °C"
    if not 0 <= reading.humidity <= 100:
        return "Вологість поза межами від 0 до 100 %"
    if any(weight.weight_g < 0 for weight in reading.weights):
        return "Вага не може бути від'ємною"
    if reading.recorded_at > now + CLOCK_TOLERANCE:
        return "Час вимірювання ще не настав"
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
    """Неправильне вимірювання відхиляється окремо й не блокує буфер.

    За прийнятими вимірюваннями сервер оновлює журнал подій R-01 - R-03.
    """
    now = utc_now()
    shelf_ids = set(
        db.scalars(
            select(models.Shelf.id).where(
                models.Shelf.refrigerator_id == device.refrigerator_id
            )
        )
    )
    repository = TelemetryRepository(db)
    result = schemas.IngestOut(accepted=0, duplicates=0, rejected=[])
    accepted_times = []
    for item in data.readings:
        problem = find_problem(item, shelf_ids, now)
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
            accepted_times.append(item.recorded_at)
        else:
            result.duplicates += 1
    if accepted_times:
        EventMonitor(db, device).refresh(min(accepted_times))
    repository.finish(device, now)
    return result


@router.post(
    "/events",
    status_code=204,
    summary="Передати подію порушення умов зберігання",
)
def add_event(data: schemas.EventIn, device: CurrentDevice, db: Db):
    """Повторне передавання тієї самої події не створює дублікат."""
    if data.shelf_id is not None:
        shelf_of(db, device.refrigerator_id, data.shelf_id)
    values = data.model_dump()
    if data.rule_code == "R-02" and data.value is None and data.ended_at:
        values["value"] = (data.ended_at - data.started_at) / timedelta(minutes=1)
    repository = TelemetryRepository(db)
    repository.add_once(
        models.StorageEvent(
            device_id=device.id,
            refrigerator_id=device.refrigerator_id,
            source="device",
            **values,
        )
    )
    EventMonitor(db, device).refresh(data.started_at)
    repository.finish(device, utc_now())
    return Response(status_code=204)
