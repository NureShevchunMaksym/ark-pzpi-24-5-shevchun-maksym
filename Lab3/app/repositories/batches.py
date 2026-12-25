"""Функції роботи з партіями продуктів."""

from datetime import date
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.orm import Session, joinedload

from app import models
from app.core.errors import ConflictError

from .base import Repository


class BatchRepository(Repository[models.Batch]):
    # Дані, потрібні для обчислення строку придатності, одним запитом.
    DETAILS = (
        joinedload(models.Batch.product)
        .joinedload(models.Product.category)
        .selectinload(models.Category.rules),
        joinedload(models.Batch.product).joinedload(models.Product.ingredient),
        joinedload(models.Batch.refrigerator).joinedload(models.Refrigerator.owner),
    )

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

    def list_in_stock(self, refrigerator_id: int) -> list[models.Batch]:
        """Партії, які фізично лежать у холодильнику, зокрема прострочені."""
        query = (
            select(models.Batch)
            .where(
                models.Batch.refrigerator_id == refrigerator_id,
                models.Batch.status.in_(("active", "expired")),
            )
            .options(*self.DETAILS)
        )
        return list(self.db.scalars(query))

    def consume(
        self, batch: models.Batch, user_id: int, quantity: Decimal, kind: str
    ) -> models.Consumption:
        """Списує кількість і додає запис до обліку в одній транзакції.

        Умова на залишок міститься в самому UPDATE, тому два одночасні
        запити не можуть списати більше, ніж є в партії. Прострочену партію
        можна лише списати, але не використати.
        """
        allowed = ("active", "expired") if kind == "discarded" else ("active",)
        result = self.db.execute(
            update(models.Batch)
            .where(
                models.Batch.id == batch.id,
                models.Batch.status.in_(allowed),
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
            self.db.add(
                models.BatchStatusChange(
                    batch_id=batch.id,
                    old_status=batch.status,
                    new_status=kind,
                    source="user",
                )
            )
            batch.status = kind
        consumption = models.Consumption(
            batch_id=batch.id, user_id=user_id, quantity=quantity, kind=kind
        )
        self.db.add(consumption)
        self._commit()
        self.db.refresh(consumption)
        return consumption
