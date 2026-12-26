"""Точка входу серверної частини."""

import asyncio
import logging
from collections.abc import Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.v1 import (
    admin,
    analysis,
    batches,
    catalog,
    device,
    recipes,
    refrigerators,
    users,
)
from app.core.errors import AppError
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.schemas import ErrorOut
from app.services.backup import BACKUP_DIR, BackupService
from app.services.lifecycle import ExpiryService

CHECK_SECONDS = 60
logger = logging.getLogger(__name__)


def check_expiry() -> None:
    with SessionLocal() as db:
        ExpiryService(db).refresh_all()


def back_up_daily() -> None:
    with SessionLocal() as db:
        BackupService(db, BACKUP_DIR).run_daily()


async def repeat(task: Callable[[], None]) -> None:
    """Щохвилини виконує завдання; помилка не зупиняє наступних запусків."""
    while True:
        try:
            await asyncio.to_thread(task)
        except Exception:
            logger.exception("Не вдалося виконати завдання %s", task.__name__)
        await asyncio.sleep(CHECK_SECONDS)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(engine)
    tasks = [asyncio.create_task(repeat(job)) for job in (check_expiry, back_up_daily)]
    yield
    for task in tasks:
        task.cancel()


app = FastAPI(
    title="Система моніторингу свіжості продуктів у холодильнику",
    version="3.0.0",
    lifespan=lifespan,
)


@app.exception_handler(AppError)
def handle_app_error(_request: Request, error: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status_code,
        content={"code": error.code, "detail": error.detail},
    )


COMMON_ERRORS = {
    401: {"model": ErrorOut, "description": "Немає або недійсні дані доступу"},
    403: {"model": ErrorOut, "description": "Недостатньо прав"},
    404: {"model": ErrorOut, "description": "Запис не знайдено"},
    409: {"model": ErrorOut, "description": "Конфлікт із наявними даними"},
    503: {"model": ErrorOut, "description": "Функція недоступна в цьому середовищі"},
}

MODULES = (
    users,
    catalog,
    recipes,
    refrigerators,
    batches,
    analysis,
    device,
    admin,
)
for module in MODULES:
    app.include_router(module.router, prefix="/api/v1", responses=COMMON_ERRORS)


@app.get("/health", tags=["Службові"], summary="Перевірити доступність сервера")
def health() -> dict[str, str]:
    return {"status": "ok"}
