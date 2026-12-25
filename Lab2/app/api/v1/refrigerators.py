"""Холодильники, полиці, пристрій і перегляд даних моніторингу."""

from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import AwareDatetime

from app import models, schemas
from app.api.deps import CurrentUser, Db, Limit, Offset, OwnedRefrigerator, shelf_of
from app.core.errors import NotFoundError
from app.core.security import hash_secret, new_secret
from app.repositories import Repository, TelemetryRepository

router = APIRouter(prefix="/refrigerators", tags=["Холодильники"])


@router.get(
    "",
    response_model=list[schemas.RefrigeratorOut],
    summary="Отримати свої холодильники",
)
def list_refrigerators(
    db: Db, user: CurrentUser, limit: Limit = 100, offset: Offset = 0
):
    return Repository(db, models.Refrigerator, "Холодильник").list(
        models.Refrigerator.owner_id == user.id, limit=limit, offset=offset
    )


@router.post(
    "",
    response_model=schemas.RefrigeratorOut,
    status_code=201,
    summary="Додати холодильник",
)
def create_refrigerator(data: schemas.RefrigeratorIn, db: Db, user: CurrentUser):
    return Repository(db, models.Refrigerator, "Холодильник").create(
        owner_id=user.id, name=data.name
    )


@router.get(
    "/{refrigerator_id}",
    response_model=schemas.RefrigeratorOut,
    summary="Отримати холодильник",
)
def get_refrigerator(refrigerator: OwnedRefrigerator):
    return refrigerator


@router.put(
    "/{refrigerator_id}",
    response_model=schemas.RefrigeratorOut,
    summary="Перейменувати холодильник",
)
def update_refrigerator(
    data: schemas.RefrigeratorIn, refrigerator: OwnedRefrigerator, db: Db
):
    return Repository(db, models.Refrigerator, "Холодильник").update(
        refrigerator, name=data.name
    )


@router.delete(
    "/{refrigerator_id}",
    status_code=204,
    summary="Видалити холодильник і пов'язані дані",
)
def delete_refrigerator(refrigerator: OwnedRefrigerator, db: Db):
    Repository(db, models.Refrigerator, "Холодильник").delete(refrigerator)


@router.get(
    "/{refrigerator_id}/shelves",
    response_model=list[schemas.ShelfOut],
    summary="Отримати полиці",
)
def list_shelves(refrigerator: OwnedRefrigerator, db: Db):
    return Repository(db, models.Shelf, "Полиця").list(
        models.Shelf.refrigerator_id == refrigerator.id,
        order_by=models.Shelf.position,
    )


@router.post(
    "/{refrigerator_id}/shelves",
    response_model=schemas.ShelfOut,
    status_code=201,
    summary="Додати полицю",
)
def create_shelf(data: schemas.ShelfIn, refrigerator: OwnedRefrigerator, db: Db):
    return Repository(db, models.Shelf, "Полиця").create(
        refrigerator_id=refrigerator.id, **data.model_dump()
    )


@router.put(
    "/{refrigerator_id}/shelves/{shelf_id}",
    response_model=schemas.ShelfOut,
    summary="Змінити полицю",
)
def update_shelf(
    shelf_id: int, data: schemas.ShelfIn, refrigerator: OwnedRefrigerator, db: Db
):
    return Repository(db, models.Shelf, "Полиця").update(
        shelf_of(db, refrigerator.id, shelf_id), **data.model_dump()
    )


@router.delete(
    "/{refrigerator_id}/shelves/{shelf_id}",
    status_code=204,
    summary="Видалити полицю",
)
def delete_shelf(shelf_id: int, refrigerator: OwnedRefrigerator, db: Db):
    Repository(db, models.Shelf, "Полиця").delete(
        shelf_of(db, refrigerator.id, shelf_id)
    )


def find_device(db: Db, refrigerator: models.Refrigerator) -> models.Device:
    device = Repository(db, models.Device, "Пристрій").find(
        models.Device.refrigerator_id == refrigerator.id
    )
    if device is None:
        raise NotFoundError("Пристрій: запис не знайдено")
    return device


@router.post(
    "/{refrigerator_id}/device",
    response_model=schemas.DeviceCreated,
    status_code=201,
    summary="Зареєструвати пристрій і видати ключ",
)
def create_device(data: schemas.DeviceIn, refrigerator: OwnedRefrigerator, db: Db):
    key = new_secret()
    device = Repository(db, models.Device, "Пристрій").create(
        refrigerator_id=refrigerator.id,
        serial_number=data.serial_number,
        key_hash=hash_secret(key),
    )
    return schemas.DeviceCreated(
        id=device.id,
        serial_number=device.serial_number,
        last_seen_at=device.last_seen_at,
        device_key=key,
    )


@router.get(
    "/{refrigerator_id}/device",
    response_model=schemas.DeviceOut,
    summary="Отримати стан пристрою",
)
def get_device(refrigerator: OwnedRefrigerator, db: Db):
    return find_device(db, refrigerator)


@router.delete(
    "/{refrigerator_id}/device",
    status_code=204,
    summary="Від'єднати пристрій і видалити його дані",
)
def delete_device(refrigerator: OwnedRefrigerator, db: Db):
    Repository(db, models.Device, "Пристрій").delete(find_device(db, refrigerator))


@router.get(
    "/{refrigerator_id}/readings",
    response_model=list[schemas.ReadingOut],
    summary="Отримати вимірювання, починаючи з найновіших",
)
def list_readings(
    refrigerator: OwnedRefrigerator,
    db: Db,
    since: Annotated[AwareDatetime | None, Query(description="Початок періоду")] = None,
    limit: Limit = 100,
    offset: Offset = 0,
):
    return TelemetryRepository(db).list_readings(refrigerator.id, since, limit, offset)


@router.get(
    "/{refrigerator_id}/events",
    response_model=list[schemas.EventOut],
    summary="Отримати журнал подій",
)
def list_events(
    refrigerator: OwnedRefrigerator, db: Db, limit: Limit = 100, offset: Offset = 0
):
    return TelemetryRepository(db).list_events(refrigerator.id, limit, offset)
