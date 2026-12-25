"""Довідник категорій, правил зберігання та продуктів."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app import models, schemas
from app.api.deps import Db, Limit, Offset, admin_only, current_user
from app.repositories import Repository

router = APIRouter(tags=["Довідник"], dependencies=[Depends(current_user)])


def categories(db: Db) -> Repository[models.Category]:
    return Repository(db, models.Category, "Категорія")


def products(db: Db) -> Repository[models.Product]:
    return Repository(db, models.Product, "Продукт")


Categories = Annotated[Repository[models.Category], Depends(categories)]


def ingredients(db: Db) -> Repository[models.Ingredient]:
    return Repository(db, models.Ingredient, "Інгредієнт")


Products = Annotated[Repository[models.Product], Depends(products)]
Ingredients = Annotated[Repository[models.Ingredient], Depends(ingredients)]


def check_links(data: schemas.ProductIn, categories: Categories, items: Ingredients):
    """Перевіряє, що категорія та інгредієнт продукту існують."""
    categories.get(data.category_id)
    if data.ingredient_id is not None:
        items.get(data.ingredient_id)


product_links = [Depends(check_links)]


@router.get(
    "/categories",
    response_model=list[schemas.CategoryOut],
    summary="Отримати категорії з правилами зберігання",
)
def list_categories(repo: Categories, limit: Limit = 100, offset: Offset = 0):
    return repo.list(limit=limit, offset=offset)


@router.post(
    "/categories",
    response_model=schemas.CategoryOut,
    status_code=201,
    dependencies=admin_only,
    summary="Створити категорію",
)
def create_category(data: schemas.CategoryIn, repo: Categories):
    return repo.create(**data.model_dump())


@router.put(
    "/categories/{category_id}",
    response_model=schemas.CategoryOut,
    dependencies=admin_only,
    summary="Змінити категорію",
)
def update_category(category_id: int, data: schemas.CategoryIn, repo: Categories):
    return repo.update(repo.get(category_id), **data.model_dump())


@router.delete(
    "/categories/{category_id}",
    status_code=204,
    dependencies=admin_only,
    summary="Видалити категорію без продуктів",
)
def delete_category(category_id: int, repo: Categories):
    repo.delete(repo.get(category_id))


@router.put(
    "/categories/{category_id}/rules/{package_state}",
    response_model=schemas.StorageRuleOut,
    dependencies=admin_only,
    summary="Створити або змінити правило зберігання",
)
def put_rule(
    category_id: int,
    package_state: schemas.PackageState,
    data: schemas.StorageRuleIn,
    category_repo: Categories,
    db: Db,
):
    category_repo.get(category_id)
    rules = Repository(db, models.StorageRule, "Правило зберігання")
    rule = rules.find(
        models.StorageRule.category_id == category_id,
        models.StorageRule.package_state == package_state,
    )
    if rule is not None:
        return rules.update(rule, **data.model_dump())
    return rules.create(
        category_id=category_id, package_state=package_state, **data.model_dump()
    )


@router.get(
    "/products",
    response_model=list[schemas.ProductOut],
    summary="Знайти продукти за назвою або штрихкодом",
)
def list_products(
    repo: Products,
    name: Annotated[str | None, Query(description="Частина назви")] = None,
    barcode: Annotated[str | None, Query(description="Штрихкод")] = None,
    limit: Limit = 100,
    offset: Offset = 0,
):
    conditions = []
    if name:
        conditions.append(models.Product.name.contains(name, autoescape=True))
    if barcode:
        conditions.append(models.Product.barcode == barcode)
    return repo.list(*conditions, limit=limit, offset=offset)


@router.post(
    "/products",
    response_model=schemas.ProductOut,
    status_code=201,
    dependencies=product_links,
    summary="Додати продукт до довідника",
)
def create_product(data: schemas.ProductIn, repo: Products):
    return repo.create(**data.model_dump())


@router.get(
    "/products/{product_id}",
    response_model=schemas.ProductOut,
    summary="Отримати продукт",
)
def get_product(product_id: int, repo: Products):
    return repo.get(product_id)


@router.put(
    "/products/{product_id}",
    response_model=schemas.ProductOut,
    dependencies=admin_only + product_links,
    summary="Змінити продукт",
)
def update_product(product_id: int, data: schemas.ProductIn, repo: Products):
    return repo.update(repo.get(product_id), **data.model_dump())


@router.delete(
    "/products/{product_id}",
    status_code=204,
    dependencies=admin_only,
    summary="Видалити продукт, який не використовується",
)
def delete_product(product_id: int, repo: Products):
    repo.delete(repo.get(product_id))


@router.get(
    "/ingredients",
    response_model=list[schemas.IngredientOut],
    summary="Отримати інгредієнти рецептів",
)
def list_ingredients(repo: Ingredients, limit: Limit = 100, offset: Offset = 0):
    return repo.list(limit=limit, offset=offset)


@router.post(
    "/ingredients",
    response_model=schemas.IngredientOut,
    status_code=201,
    dependencies=admin_only,
    summary="Створити інгредієнт",
)
def create_ingredient(data: schemas.IngredientIn, repo: Ingredients):
    return repo.create(**data.model_dump())


@router.put(
    "/ingredients/{ingredient_id}",
    response_model=schemas.IngredientOut,
    dependencies=admin_only,
    summary="Змінити інгредієнт",
)
def update_ingredient(
    ingredient_id: int, data: schemas.IngredientIn, repo: Ingredients
):
    return repo.update(repo.get(ingredient_id), **data.model_dump())


@router.delete(
    "/ingredients/{ingredient_id}",
    status_code=204,
    dependencies=admin_only,
    summary="Видалити інгредієнт, який не використовується в рецептах",
)
def delete_ingredient(ingredient_id: int, repo: Ingredients):
    repo.delete(repo.get(ingredient_id))
