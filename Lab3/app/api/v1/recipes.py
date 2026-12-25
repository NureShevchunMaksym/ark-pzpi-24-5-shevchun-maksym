"""Каталог рецептів."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app import models, schemas
from app.api.deps import Db, Limit, Offset, admin_only, current_user
from app.repositories import RecipeRepository

router = APIRouter(
    prefix="/recipes", tags=["Рецепти"], dependencies=[Depends(current_user)]
)


def recipes(db: Db) -> RecipeRepository:
    return RecipeRepository(db)


Recipes = Annotated[RecipeRepository, Depends(recipes)]


@router.get(
    "", response_model=list[schemas.RecipeOut], summary="Отримати каталог рецептів"
)
def list_recipes(repo: Recipes, limit: Limit = 100, offset: Offset = 0):
    return repo.list(limit=limit, offset=offset)


@router.post(
    "",
    response_model=schemas.RecipeOut,
    status_code=201,
    dependencies=admin_only,
    summary="Створити рецепт",
)
def create_recipe(data: schemas.RecipeIn, repo: Recipes):
    return repo.save(models.Recipe(), data.model_dump())


@router.put(
    "/{recipe_id}",
    response_model=schemas.RecipeOut,
    dependencies=admin_only,
    summary="Змінити рецепт",
)
def update_recipe(recipe_id: int, data: schemas.RecipeIn, repo: Recipes):
    return repo.save(repo.get(recipe_id), data.model_dump())


@router.delete(
    "/{recipe_id}",
    status_code=204,
    dependencies=admin_only,
    summary="Видалити рецепт",
)
def delete_recipe(recipe_id: int, repo: Recipes):
    repo.delete(repo.get(recipe_id))
