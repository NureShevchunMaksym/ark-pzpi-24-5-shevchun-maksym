"""Життєвий цикл партії та строки придатності (правило R-04)."""

from datetime import date, datetime, timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app import models
from app.core.errors import InvalidDataError
from app.core.i18n import local_date
from app.db.base import utc_now
from app.repositories import BatchRepository


def storage_rule(product: models.Product, opened: bool) -> models.StorageRule | None:
    state = "opened" if opened else "sealed"
    rules = product.category.rules
    return next((rule for rule in rules if rule.package_state == state), None)


def effective_expiry(batch: models.Batch) -> date:
    """Остання дата придатності з урахуванням часу відкриття упаковки."""
    if batch.opened_at is None:
        return batch.expires_on
    rule = storage_rule(batch.product, opened=True)
    if rule is None:
        return batch.expires_on
    opened_on = local_date(batch.opened_at, batch.refrigerator.owner.timezone)
    return min(batch.expires_on, opened_on + timedelta(days=rule.shelf_life_days))


def default_expiry(product: models.Product, today: date) -> date:
    """Дата придатності за правилом категорії, якщо користувач її не вказав."""
    rule = storage_rule(product, opened=False)
    if rule is None:
        raise InvalidDataError("Вкажіть дату придатності: для категорії немає правила")
    return today + timedelta(days=rule.shelf_life_days)


class ExpiryService:
    """Переводить партії у стан «прострочена» та створює події R-04."""

    def __init__(self, db: Session):
        self.db = db

    def refresh_all(self, now: datetime | None = None) -> int:
        """Перевіряє активні партії; повертає кількість прострочених."""
        now = now or utc_now()
        latest_date = now.date() + timedelta(days=1)  # найбільше випередження UTC
        query = (
            select(models.Batch)
            .where(
                models.Batch.status == "active",
                or_(
                    models.Batch.expires_on < latest_date,
                    models.Batch.opened_at.is_not(None),
                ),
            )
            .options(*BatchRepository.DETAILS)
        )
        candidates = self.db.scalars(query).all()
        expired = [batch for batch in candidates if self._mark(batch, now)]
        self.db.commit()
        return len(expired)

    def refresh(self, batch: models.Batch, now: datetime | None = None) -> None:
        """Узгоджує стан партії після зміни дати придатності або відкриття."""
        now = now or utc_now()
        if batch.status == "expired" and not self._is_expired(batch, now):
            batch.status = "active"
            self.db.add(self._change(batch, "expired", "active", "user", now))
            for event in self._open_events(batch):
                event.ended_at = max(now, event.started_at)
        elif batch.status == "active":
            self._mark(batch, now)
        self.db.commit()
        self.db.refresh(batch)

    def _mark(self, batch: models.Batch, now: datetime) -> bool:
        if not self._is_expired(batch, now):
            return False
        # Умова на стан не дає двом одночасним перевіркам створити дві події.
        result = self.db.execute(
            update(models.Batch)
            .where(models.Batch.id == batch.id, models.Batch.status == "active")
            .values(status="expired")
        )
        if result.rowcount == 0:
            return False
        self.db.add(self._change(batch, "active", "expired", "server", now))
        self.db.add(
            models.StorageEvent(
                refrigerator_id=batch.refrigerator_id,
                batch_id=batch.id,
                source="server",
                rule_code="R-04",
                started_at=now,
            )
        )
        return True

    @staticmethod
    def _is_expired(batch: models.Batch, now: datetime) -> bool:
        today = local_date(now, batch.refrigerator.owner.timezone)
        return effective_expiry(batch) < today

    @staticmethod
    def _change(
        batch: models.Batch, old: str, new: str, source: str, now: datetime
    ) -> models.BatchStatusChange:
        return models.BatchStatusChange(
            batch_id=batch.id,
            old_status=old,
            new_status=new,
            source=source,
            changed_at=now,
        )

    def _open_events(self, batch: models.Batch) -> list[models.StorageEvent]:
        return list(
            self.db.scalars(
                select(models.StorageEvent).where(
                    models.StorageEvent.batch_id == batch.id,
                    models.StorageEvent.ended_at.is_(None),
                )
            )
        )
