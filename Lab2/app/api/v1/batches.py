"""Партії продуктів та облік їх використання."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from app import models, schemas
from app.api.deps import (
    CurrentUser,
    Db,
    Limit,
    Offset,
    OwnedBatch,
    OwnedRefrigerator,
    shelf_of,
)
from app.repositories import BatchRepository, Repository

router = APIRouter(tags=["Партії"])


@router.get(
    "/refrigerators/{refrigerator_id}/batches",
    response_model=list[schemas.BatchOut],
    summary="Отримати партії за датою придатності",
)
def list_batches(
    refrigerator: OwnedRefrigerator,
    db: Db,
    status: Annotated[
        schemas.BatchStatus | None, Query(description="Стан партії")
    ] = None,
    expires_before: Annotated[
        date | None, Query(description="Придатні не довше вказаної дати")
    ] = None,
    limit: Limit = 100,
    offset: Offset = 0,
):
    return BatchRepository(db).list_for_refrigerator(
        refrigerator.id, status, expires_before, limit, offset
    )


@router.post(
    "/refrigerators/{refrigerator_id}/batches",
    response_model=schemas.BatchOut,
    status_code=201,
    summary="Додати партію",
)
def create_batch(data: schemas.BatchIn, refrigerator: OwnedRefrigerator, db: Db):
    Repository(db, models.Product, "Продукт").get(data.product_id)
    if data.shelf_id is not None:
        shelf_of(db, refrigerator.id, data.shelf_id)
    return BatchRepository(db).create(
        refrigerator_id=refrigerator.id,
        product_id=data.product_id,
        shelf_id=data.shelf_id,
        quantity_initial=data.quantity,
        quantity_left=data.quantity,
        expires_on=data.expires_on,
        opened_at=data.opened_at,
    )


@router.get(
    "/batches/{batch_id}", response_model=schemas.BatchOut, summary="Отримати партію"
)
def get_batch(batch: OwnedBatch):
    return batch


@router.patch(
    "/batches/{batch_id}",
    response_model=schemas.BatchOut,
    summary="Змінити полицю, дату придатності або час відкриття",
)
def update_batch(data: schemas.BatchUpdate, batch: OwnedBatch, db: Db):
    changes = data.model_dump(exclude_unset=True)
    if changes.get("shelf_id") is not None:
        shelf_of(db, batch.refrigerator_id, changes["shelf_id"])
    return BatchRepository(db).update(batch, **changes)


@router.delete("/batches/{batch_id}", status_code=204, summary="Видалити партію")
def delete_batch(batch: OwnedBatch, db: Db):
    BatchRepository(db).delete(batch)


@router.post(
    "/batches/{batch_id}/consumptions",
    response_model=schemas.ConsumptionOut,
    status_code=201,
    summary="Зафіксувати використання або списання",
)
def create_consumption(
    data: schemas.ConsumptionIn, batch: OwnedBatch, user: CurrentUser, db: Db
):
    return BatchRepository(db).consume(batch, user.id, data.quantity, data.kind)


@router.get(
    "/batches/{batch_id}/consumptions",
    response_model=list[schemas.ConsumptionOut],
    summary="Отримати історію використання партії",
)
def list_consumptions(
    batch: OwnedBatch, db: Db, limit: Limit = 100, offset: Offset = 0
):
    return Repository(db, models.Consumption, "Використання").list(
        models.Consumption.batch_id == batch.id, limit=limit, offset=offset
    )
