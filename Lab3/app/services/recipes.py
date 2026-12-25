"""Добір рецептів із наявних продуктів."""

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import models

from .llm import RecipeAssistant
from .priority import Priority, PriorityService


@dataclass(frozen=True)
class SuggestedIngredient:
    name: str
    quantity: Decimal | None = None
    unit: str | None = None


@dataclass(frozen=True)
class Suggestion:
    source: str  # catalog або llm
    name: str
    steps: str
    score: float
    ingredients: list[SuggestedIngredient]


@dataclass
class Stock:
    """Запас одного інгредієнта в певній одиниці виміру."""

    quantity: Decimal = Decimal(0)
    priority: float = 0.0


class RecipeService:
    """Пропонує рецепти, починаючи з тих, що рятують продукти від псування."""

    def __init__(
        self,
        db: Session,
        refrigerator: models.Refrigerator,
        assistant: RecipeAssistant | None = None,
    ):
        self.db = db
        self.locale = refrigerator.owner.locale
        self.assistant = assistant
        self.available = [
            item
            for item in PriorityService(db, refrigerator).evaluate()
            if item.level != "expired"
        ]

    def suggest(self, limit: int) -> list[Suggestion]:
        """Якщо мовна модель недоступна, використовується лише каталог."""
        generated = self._from_assistant() if self.assistant else []
        return (generated + self._from_catalog())[:limit]

    def _from_catalog(self) -> list[Suggestion]:
        stock = self._stock()
        query = select(models.Recipe).options(
            selectinload(models.Recipe.ingredients).joinedload(
                models.RecipeIngredient.ingredient
            )
        )
        suggestions = [
            self._to_suggestion(recipe, stock)
            for recipe in self.db.scalars(query)
            if self._is_possible(recipe, stock)
        ]
        return sorted(suggestions, key=lambda item: (-item.score, item.name))

    def _stock(self) -> dict[tuple[int, str], Stock]:
        stock: dict[tuple[int, str], Stock] = {}
        for item in self.available:
            product = item.batch.product
            if product.ingredient_id is None:
                continue
            entry = stock.setdefault((product.ingredient_id, product.unit), Stock())
            entry.quantity += item.batch.quantity_left
            entry.priority = max(entry.priority, item.score)
        return stock

    @staticmethod
    def _is_possible(
        recipe: models.Recipe, stock: dict[tuple[int, str], Stock]
    ) -> bool:
        """Усі інгредієнти мають бути в наявності в достатній кількості."""
        return bool(recipe.ingredients) and all(
            (entry := stock.get((item.ingredient_id, item.unit))) is not None
            and entry.quantity >= item.quantity
            for item in recipe.ingredients
        )

    def _to_suggestion(
        self, recipe: models.Recipe, stock: dict[tuple[int, str], Stock]
    ) -> Suggestion:
        priorities = [
            stock[item.ingredient_id, item.unit].priority for item in recipe.ingredients
        ]
        return Suggestion(
            source="catalog",
            name=self._localized(recipe, "name"),
            steps=self._localized(recipe, "steps"),
            score=self._average(priorities),
            ingredients=[
                SuggestedIngredient(
                    self._localized(item.ingredient, "name"), item.quantity, item.unit
                )
                for item in recipe.ingredients
            ],
        )

    def _from_assistant(self) -> list[Suggestion]:
        scores = self._scores_by_name(self.available)
        recipe = self.assistant.propose(list(scores), self.locale)
        if recipe is None:
            return []
        return [
            Suggestion(
                source="llm",
                name=recipe.name,
                steps=recipe.steps,
                score=self._average([scores[name] for name in recipe.products]),
                ingredients=[SuggestedIngredient(name) for name in recipe.products],
            )
        ]

    @staticmethod
    def _scores_by_name(items: list[Priority]) -> dict[str, float]:
        scores: dict[str, float] = {}
        for item in items:  # впорядковано за спаданням пріоритету
            scores.setdefault(item.batch.product.name, item.score)
        return scores

    @staticmethod
    def _average(values: list[float]) -> float:
        return round(sum(values) / len(values), 1)

    def _localized(self, entity, field: str) -> str:
        return getattr(entity, f"{field}_{self.locale}")
