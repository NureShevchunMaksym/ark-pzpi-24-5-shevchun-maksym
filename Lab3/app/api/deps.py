"""Спільні залежності маршрутів: сеанс БД, автентифікація, права доступу."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Query, Request, Security
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app import models
from app.core.errors import ForbiddenError, NotFoundError, UnauthorizedError
from app.core.security import hash_secret
from app.db.base import utc_now
from app.db.session import get_db
from app.repositories import Repository

Db = Annotated[Session, Depends(get_db)]
Limit = Annotated[int, Query(ge=1, le=500, description="Кількість записів")]
Offset = Annotated[int, Query(ge=0, description="Кількість пропущених записів")]

bearer = HTTPBearer(auto_error=False, description="Токен користувача")
device_key_header = APIKeyHeader(
    name="X-Device-Key", auto_error=False, description="Ключ пристрою"
)


def current_token(
    db: Db,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
) -> models.AccessToken:
    if credentials is None:
        raise UnauthorizedError("Потрібен токен доступу")
    token = Repository(db, models.AccessToken, "Токен").find(
        models.AccessToken.token_hash == hash_secret(credentials.credentials),
        models.AccessToken.expires_at > utc_now(),
    )
    if token is None:
        raise UnauthorizedError("Токен недійсний або строк його дії минув")
    return token


CurrentToken = Annotated[models.AccessToken, Depends(current_token)]


def current_user(token: CurrentToken) -> models.User:
    if not token.user.is_active:
        raise ForbiddenError("Обліковий запис заблоковано")
    return token.user


CurrentUser = Annotated[models.User, Depends(current_user)]


def require_admin(user: CurrentUser) -> models.User:
    if user.role != "admin":
        raise ForbiddenError("Дія доступна лише адміністратору")
    return user


AdminUser = Annotated[models.User, Depends(require_admin)]


def log_admin_action(request: Request, db: Db, admin: AdminUser) -> Iterator[None]:
    """Перевіряє права та записує успішну зміну до журналу адміністрування."""
    admin_id = admin.id
    yield
    if request.method != "GET":
        # Після відновлення копії запису про цього адміністратора може не бути.
        author = db.get(models.User, admin_id)
        db.add(
            models.AdminAction(
                user_id=author and author.id,
                action=f"{request.method} {request.url.path}",
            )
        )
        db.commit()


# Запис створюється до надсилання відповіді клієнту.
admin_only = [Depends(log_admin_action, scope="function")]


def current_device(
    db: Db, key: Annotated[str | None, Security(device_key_header)]
) -> models.Device:
    if key is None:
        raise UnauthorizedError("Потрібен ключ пристрою")
    device = Repository(db, models.Device, "Пристрій").find(
        models.Device.key_hash == hash_secret(key)
    )
    if device is None:
        raise UnauthorizedError("Ключ пристрою недійсний")
    return device


CurrentDevice = Annotated[models.Device, Depends(current_device)]


def owned_refrigerator(
    refrigerator_id: int, db: Db, user: CurrentUser
) -> models.Refrigerator:
    """Чужий холодильник не відрізняється від неіснуючого (404)."""
    entity = db.get(models.Refrigerator, refrigerator_id)
    if entity is None or entity.owner_id != user.id:
        raise NotFoundError("Холодильник: запис не знайдено")
    return entity


OwnedRefrigerator = Annotated[models.Refrigerator, Depends(owned_refrigerator)]


def owned_batch(batch_id: int, db: Db, user: CurrentUser) -> models.Batch:
    batch = Repository(db, models.Batch, "Партія").get(batch_id)
    refrigerator = db.get(models.Refrigerator, batch.refrigerator_id)
    if refrigerator.owner_id != user.id:
        raise NotFoundError("Партія: запис не знайдено")
    return batch


OwnedBatch = Annotated[models.Batch, Depends(owned_batch)]


def shelf_of(db: Session, refrigerator_id: int, shelf_id: int) -> models.Shelf:
    shelf = db.get(models.Shelf, shelf_id)
    if shelf is None or shelf.refrigerator_id != refrigerator_id:
        raise NotFoundError("Полиця: запис не знайдено")
    return shelf
