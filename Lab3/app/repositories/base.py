"""Спільні функції роботи з базою даних."""

from typing import Generic, TypeVar

from sqlalchemy import Select, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.db.base import Base

ModelT = TypeVar("ModelT", bound=Base)


class Repository(Generic[ModelT]):
    """Спільні операції створення, читання, оновлення та видалення."""

    def __init__(self, db: Session, model: type[ModelT], title: str):
        self.db = db
        self.model = model
        self.title = title

    def create(self, **values) -> ModelT:
        entity = self.model(**values)
        self.db.add(entity)
        self._commit()
        self.db.refresh(entity)
        return entity

    def get(self, entity_id: int) -> ModelT:
        entity = self.db.get(self.model, entity_id)
        if entity is None:
            raise NotFoundError(f"{self.title}: запис не знайдено")
        return entity

    def find(self, *conditions) -> ModelT | None:
        return self.db.scalar(select(self.model).where(*conditions))

    def list(self, *conditions, order_by=None, limit=100, offset=0) -> list[ModelT]:
        query: Select = select(self.model).where(*conditions)
        query = query.order_by(self.model.id if order_by is None else order_by)
        return list(self.db.scalars(query.limit(limit).offset(offset)))

    def update(self, entity: ModelT, **values) -> ModelT:
        for field, value in values.items():
            setattr(entity, field, value)
        self._commit()
        self.db.refresh(entity)
        return entity

    def delete(self, entity: ModelT) -> None:
        self.db.delete(entity)
        self._commit()

    def _commit(self) -> None:
        """Фіксує зміни; порушення обмежень БД перетворює на помилку 409."""
        try:
            self.db.commit()
        except IntegrityError as error:
            self.db.rollback()
            raise ConflictError(
                f"{self.title}: порушено унікальність або зв'язок даних"
            ) from error
