"""Точка входу серверної частини."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.v1 import batches, catalog, device, refrigerators, users
from app.core.errors import AppError
from app.db.base import Base
from app.db.session import engine
from app.schemas import ErrorOut


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(
    title="Система моніторингу свіжості продуктів у холодильнику",
    version="1.0.0",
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
}

for module in (users, catalog, refrigerators, batches, device):
    app.include_router(module.router, prefix="/api/v1", responses=COMMON_ERRORS)


@app.get("/health", tags=["Службові"], summary="Перевірити доступність сервера")
def health() -> dict[str, str]:
    return {"status": "ok"}
