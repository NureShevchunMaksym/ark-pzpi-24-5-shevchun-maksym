"""Функції роботи з партіями продуктів."""

from datetime import date
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import models
from app.core.errors import ConflictError

from .base import Repository


class BatchRepository(Repository[models.Batch]):
    def __init__(self, db: Session):
        super().__init__(db, models.Batch, "Партія")

    def list_for_refrigerator(
        self,
        refrigerator_id: int,
        status: str | None,
        expires_before: date | None,
        limit: int,
        offset: int,
    ) -> list[models.Batch]:
        conditions = [models.Batch.refrigerator_id == refrigerator_id]
        if status is not None:
            conditions.append(models.Batch.status == status)
        if expires_before is not None:
            conditions.append(models.Batch.expires_on <= expires_before)
        query = (
            select(models.Batch)
            .where(*conditions)
            .order_by(models.Batch.expires_on, models.Batch.id)
        )
        return list(self.db.scalars(query.limit(limit).offset(offset)))

    def consume(
        self, batch: models.Batch, user_id: int, quantity: Decimal, kind: str
    ) -> models.Consumption:
        """Списує кількість і додає запис до обліку в одній транзакції.

        Умова на залишок міститься в самому UPDATE, тому два одночасні
        запити не можуть списати більше, ніж є в партії.
        """
        result = self.db.execute(
            update(models.Batch)
            .where(
                models.Batch.id == batch.id,
                models.Batch.status == "active",
                models.Batch.quantity_left >= quantity,
            )
            .values(quantity_left=models.Batch.quantity_left - quantity)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount == 0:
            self.db.rollback()
            raise ConflictError("Партія неактивна або залишок менший за вказаний")

        self.db.refresh(batch)
        if batch.quantity_left == 0:
            batch.status = kind
        consumption = models.Consumption(
            batch_id=batch.id, user_id=user_id, quantity=quantity, kind=kind
        )
        self.db.add(consumption)
        self._commit()
        self.db.refresh(consumption)
        return consumption
