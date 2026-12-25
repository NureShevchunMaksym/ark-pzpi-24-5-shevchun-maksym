"""Функції адміністрування: користувачі, налаштування, копії, обмін даними."""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import delete

from app import models, schemas
from app.api.deps import AdminUser, Db, Limit, Offset, admin_only
from app.core.errors import ConflictError
from app.repositories import Repository
from app.services.backup import BACKUP_DIR, BackupService
from app.services.settings import SettingsService, SystemSettings
from app.services.transfer import CatalogTransfer

router = APIRouter(prefix="/admin", tags=["Адміністрування"], dependencies=admin_only)


def users(db: Db) -> Repository[models.User]:
    return Repository(db, models.User, "Користувач")


def backup_directory() -> Path:
    return BACKUP_DIR


def backups(
    db: Db, directory: Annotated[Path, Depends(backup_directory)]
) -> BackupService:
    return BackupService(db, directory)


Users = Annotated[Repository[models.User], Depends(users)]
Backups = Annotated[BackupService, Depends(backups)]


def other_user(user_id: int, repo: Users, admin: AdminUser) -> models.User:
    """Заборона змінювати себе гарантує, що в системі лишиться адміністратор."""
    if user_id == admin.id:
        raise ConflictError("Адміністратор не може змінити власний обліковий запис")
    return repo.get(user_id)


OtherUser = Annotated[models.User, Depends(other_user)]


@router.get(
    "/users", response_model=list[schemas.UserOut], summary="Отримати користувачів"
)
def list_users(
    repo: Users,
    email: Annotated[str | None, Query(description="Частина адреси")] = None,
    limit: Limit = 100,
    offset: Offset = 0,
):
    conditions = []
    if email:
        conditions.append(models.User.email.contains(email.lower(), autoescape=True))
    return repo.list(*conditions, limit=limit, offset=offset)


@router.patch(
    "/users/{user_id}",
    response_model=schemas.UserOut,
    summary="Змінити роль або заблокувати користувача",
)
def update_user(data: schemas.UserAdminUpdate, user: OtherUser, repo: Users, db: Db):
    if data.is_active is False:  # блокування одразу завершує всі сеанси
        db.execute(
            delete(models.AccessToken).where(models.AccessToken.user_id == user.id)
        )
    return repo.update(user, **data.model_dump(exclude_unset=True))


@router.delete(
    "/users/{user_id}", status_code=204, summary="Видалити користувача і його дані"
)
def delete_user(user: OtherUser, repo: Users):
    repo.delete(user)


@router.get(
    "/settings",
    response_model=SystemSettings,
    summary="Отримати параметри бізнес-логіки",
)
def get_settings(db: Db):
    return SettingsService(db).load()


@router.patch(
    "/settings",
    response_model=SystemSettings,
    summary="Змінити параметри бізнес-логіки",
)
def update_settings(data: dict[str, float], db: Db):
    return SettingsService(db).update(data)


@router.get(
    "/export",
    response_model=schemas.CatalogFile,
    summary="Експортувати довідники та налаштування",
)
def export_catalog(db: Db):
    return CatalogTransfer(db).export()


@router.post(
    "/import",
    response_model=schemas.ImportOut,
    summary="Імпортувати довідники та налаштування",
)
def import_catalog(data: schemas.CatalogFile, db: Db):
    return CatalogTransfer(db).load(data)


@router.get(
    "/backups",
    response_model=list[schemas.BackupOut],
    summary="Отримати список резервних копій",
)
def list_backups(service: Backups):
    return service.list()


@router.post(
    "/backups",
    response_model=schemas.BackupOut,
    status_code=201,
    summary="Створити резервну копію",
)
def create_backup(service: Backups):
    return service.create()


@router.post(
    "/backups/{name}/restore",
    response_model=schemas.RestoreOut,
    summary="Відновити базу з резервної копії",
)
def restore_backup(name: str, service: Backups):
    """Усі користувачі мають увійти знову. Попередній стан зберігається в копії."""
    previous = service.restore(name)
    return schemas.RestoreOut(restored=name, previous_state=previous.name)


@router.delete("/backups/{name}", status_code=204, summary="Видалити резервну копію")
def delete_backup(name: str, service: Backups):
    service.delete(name)


@router.get(
    "/actions",
    response_model=list[schemas.AdminActionOut],
    summary="Отримати журнал дій адміністраторів",
)
def list_actions(db: Db, limit: Limit = 100, offset: Offset = 0):
    return Repository(db, models.AdminAction, "Дія").list(
        order_by=models.AdminAction.id.desc(), limit=limit, offset=offset
    )
