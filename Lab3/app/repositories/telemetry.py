"""Збереження та читання даних пристрою."""

from datetime import datetime

from sqlalchemy import Select, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app import models


class TelemetryRepository:
    """Збереження та читання даних, отриманих від пристрою."""

    def __init__(self, db: Session):
        self.db = db

    def add_once(self, entity: models.Reading | models.StorageEvent) -> bool:
        """Додає запис, якщо повідомлення ще не надходило від пристрою.

        Повертає False для повторного повідомлення. Точка збереження
        дозволяє відхилити один запис, не скасовуючи решту пакета.
        """
        model = type(entity)
        known = self.db.scalar(
            select(model.id).where(
                model.device_id == entity.device_id,
                model.message_id == entity.message_id,
            )
        )
        if known is not None:
            return False
        try:
            with self.db.begin_nested():
                self.db.add(entity)
        except IntegrityError:
            return False
        return True

    def finish(self, device: models.Device, seen_at: datetime) -> None:
        device.last_seen_at = seen_at
        self.db.commit()

    def list_readings(
        self, refrigerator_id: int, since: datetime | None, limit: int, offset: int
    ) -> list[models.Reading]:
        query: Select = (
            select(models.Reading)
            .join(models.Device, models.Device.id == models.Reading.device_id)
            .where(models.Device.refrigerator_id == refrigerator_id)
        )
        if since is not None:
            query = query.where(models.Reading.recorded_at >= since)
        query = query.options(selectinload(models.Reading.weights)).order_by(
            models.Reading.recorded_at.desc(), models.Reading.id.desc()
        )
        return list(self.db.scalars(query.limit(limit).offset(offset)))

    def list_events(
        self,
        refrigerator_id: int,
        rule_code: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[models.StorageEvent]:
        event = models.StorageEvent
        query = select(event).where(event.refrigerator_id == refrigerator_id)
        if rule_code is not None:
            query = query.where(event.rule_code == rule_code)
        query = query.options(
            joinedload(event.batch).joinedload(models.Batch.product),
            joinedload(event.shelf),
        ).order_by(event.started_at.desc(), event.id.desc())
        return list(self.db.scalars(query.limit(limit).offset(offset)))
