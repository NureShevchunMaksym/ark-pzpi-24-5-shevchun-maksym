"""Результати бізнес-логіки: пріоритети, події, рецепти, статистика."""

import csv
import io
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app import models, schemas
from app.api.deps import Db, Limit, Offset, OwnedRefrigerator
from app.core.i18n import Localizer
from app.db.base import utc_now
from app.repositories import TelemetryRepository
from app.services.llm import RecipeAssistant
from app.services.priority import Priority, PriorityService
from app.services.recipes import RecipeService
from app.services.settings import SettingsService
from app.services.statistics import StatisticsService

router = APIRouter(prefix="/refrigerators/{refrigerator_id}", tags=["Аналіз"])
assistant = RecipeAssistant.from_environment()


def get_assistant() -> RecipeAssistant | None:
    return assistant


Assistant = Annotated[RecipeAssistant | None, Depends(get_assistant)]
RuleFilter = Annotated[schemas.RuleCode | None, Query(description="Код правила")]


@router.get(
    "/priorities",
    response_model=list[schemas.PriorityOut],
    summary="Дізнатися, які продукти використати першими",
)
def list_priorities(refrigerator: OwnedRefrigerator, db: Db):
    return [to_priority(item) for item in PriorityService(db, refrigerator).evaluate()]


def to_priority(item: Priority) -> schemas.PriorityOut:
    return schemas.PriorityOut(
        batch_id=item.batch.id,
        product=item.batch.product.name,
        quantity_left=item.batch.quantity_left,
        unit=item.batch.product.unit,
        expires_on=item.expires_on,
        days_left=item.days_left,
        score=item.score,
        level=item.level,
        message=item.message,
        factors=[
            schemas.FactorOut(
                rule_code=factor.rule_code,
                weight=factor.weight,
                severity=round(factor.severity, 3),
                points=round(factor.points, 1),
            )
            for factor in item.factors
        ],
    )


@router.get(
    "/recipes",
    response_model=list[schemas.SuggestionOut],
    summary="Підібрати рецепти з наявних продуктів",
)
def suggest_recipes(
    refrigerator: OwnedRefrigerator,
    db: Db,
    helper: Assistant,
    use_llm: Annotated[
        bool, Query(description="Додати рецепт мовної моделі, якщо її підключено")
    ] = False,
    limit: Annotated[int, Query(ge=1, le=50)] = 5,
):
    return RecipeService(db, refrigerator, helper if use_llm else None).suggest(limit)


@router.get(
    "/statistics",
    response_model=schemas.StatisticsOut,
    summary="Отримати показники холодильника за період",
)
def get_statistics(
    refrigerator: OwnedRefrigerator,
    db: Db,
    days: Annotated[int, Query(ge=1, le=366, description="Тривалість, днів")] = 30,
):
    until = utc_now()
    service = StatisticsService(db, refrigerator.id)
    return service.calculate(until - timedelta(days=days), until)


@router.get(
    "/thresholds",
    response_model=schemas.ThresholdsOut,
    summary="Отримати чинні пороги виявлення подій",
)
def get_thresholds(refrigerator: OwnedRefrigerator, db: Db):
    return SettingsService(db).thresholds(refrigerator.id)


@router.put(
    "/thresholds",
    response_model=schemas.ThresholdsOut,
    summary="Задати власні пороги холодильника",
)
def put_thresholds(data: schemas.ThresholdsIn, refrigerator: OwnedRefrigerator, db: Db):
    return SettingsService(db).set_thresholds(refrigerator.id, data.model_dump())


@router.get(
    "/events",
    response_model=list[schemas.EventOut],
    summary="Отримати журнал подій",
)
def list_events(
    refrigerator: OwnedRefrigerator,
    db: Db,
    rule_code: RuleFilter = None,
    limit: Limit = 100,
    offset: Offset = 0,
):
    localizer = Localizer.for_user(refrigerator.owner)
    events = TelemetryRepository(db).list_events(
        refrigerator.id, rule_code, limit, offset
    )
    return [to_event(event, localizer) for event in events]


def to_event(event: models.StorageEvent, localizer: Localizer) -> schemas.EventOut:
    fields = schemas.EventOut.model_fields.keys() - {"message"}
    values = {field: getattr(event, field) for field in fields}
    return schemas.EventOut(message=localizer.event(event), **values)


@router.get(
    "/events.csv",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}}},
    summary="Експортувати журнал подій у CSV",
)
def export_events(refrigerator: OwnedRefrigerator, db: Db):
    """Час подано в поясі користувача, текст - його мовою."""
    localizer = Localizer.for_user(refrigerator.owner)
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(localizer.text("columns").split(";"))
    for event in TelemetryRepository(db).list_events(refrigerator.id):
        writer.writerow(
            [
                event.rule_code,
                localizer.event(event),
                localizer.moment(event.started_at),
                localizer.moment(event.ended_at),
                event.source,
            ]
        )
    return Response(
        buffer.getvalue().encode("utf-8-sig"),  # позначка потрібна для Excel
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="events.csv"'},
    )
