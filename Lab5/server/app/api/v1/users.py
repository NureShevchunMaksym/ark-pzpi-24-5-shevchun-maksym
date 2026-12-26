"""Реєстрація, вхід і обліковий запис користувача."""

from datetime import timedelta

from fastapi import APIRouter

from app import models, schemas
from app.api.deps import CurrentToken, CurrentUser, Db
from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.security import hash_password, hash_secret, new_secret, verify_password
from app.db.base import utc_now
from app.repositories import Repository

TOKEN_LIFETIME = timedelta(days=7)

router = APIRouter(tags=["Користувачі"])


@router.post(
    "/auth/register",
    response_model=schemas.UserOut,
    status_code=201,
    summary="Зареєструвати користувача",
)
def register(data: schemas.RegisterIn, db: Db):
    return Repository(db, models.User, "Користувач").create(
        email=data.email.lower(),
        password_hash=hash_password(data.password),
        locale=data.locale,
        timezone=data.timezone,
        units=data.units,
    )


@router.post(
    "/auth/login", response_model=schemas.TokenOut, summary="Отримати токен доступу"
)
def login(data: schemas.LoginIn, db: Db):
    user = Repository(db, models.User, "Користувач").find(
        models.User.email == data.email.lower()
    )
    if user is None or not verify_password(data.password, user.password_hash):
        raise UnauthorizedError("Неправильна електронна адреса або пароль")
    if not user.is_active:
        raise ForbiddenError("Обліковий запис заблоковано")
    secret = new_secret()
    token = Repository(db, models.AccessToken, "Токен").create(
        user_id=user.id,
        token_hash=hash_secret(secret),
        expires_at=utc_now() + TOKEN_LIFETIME,
    )
    return schemas.TokenOut(access_token=secret, expires_at=token.expires_at)


@router.post("/auth/logout", status_code=204, summary="Скасувати поточний токен")
def logout(token: CurrentToken, db: Db):
    Repository(db, models.AccessToken, "Токен").delete(token)


@router.get(
    "/users/me", response_model=schemas.UserOut, summary="Переглянути свій профіль"
)
def get_me(user: CurrentUser):
    return user


@router.patch(
    "/users/me",
    response_model=schemas.UserOut,
    summary="Змінити мову, часовий пояс або одиниці виміру",
)
def update_me(data: schemas.UserUpdate, user: CurrentUser, db: Db):
    return Repository(db, models.User, "Користувач").update(
        user, **data.model_dump(exclude_unset=True)
    )


@router.delete(
    "/users/me", status_code=204, summary="Видалити обліковий запис і всі дані"
)
def delete_me(user: CurrentUser, db: Db):
    Repository(db, models.User, "Користувач").delete(user)
