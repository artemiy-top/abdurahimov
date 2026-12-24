"""Публичный поиск без доступа к персональным данным."""

from decimal import Decimal
from typing import Annotated, Literal, TypedDict

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import Engine, RowMapping
from sqlalchemy.exc import OperationalError, TimeoutError

from app.catalog.model import normalize
from app.catalog.search import find_products

router = APIRouter(prefix="/api/v1")


class Nutrients(TypedDict):
    kcal: str
    protein: str
    fat: str
    carbs: str


class Product(TypedDict):
    id: str
    kind: Literal["basic", "dish", "branded"]
    revision: int
    original_name: str
    name_ru: str | None
    brand: str | None
    per_100g: Nutrients


class Search(TypedDict):
    items: list[Product]


class Error(TypedDict):
    code: str
    message: str


class InvalidQuery(Error):
    field: str


def decimal_string(value: Decimal) -> str:
    return format(value.normalize(), "f")


def product(row: RowMapping) -> Product:
    return Product(
        id=str(row["id"]),
        kind=row["kind"],
        revision=row["revision"],
        original_name=row["original_name"],
        name_ru=row["name_ru"],
        brand=row["brand"],
        per_100g=Nutrients(
            kcal=decimal_string(row["kcal"]),
            protein=decimal_string(row["protein"]),
            fat=decimal_string(row["fat"]),
            carbs=decimal_string(row["carbs"]),
        ),
    )


def invalid_query(field: str) -> JSONResponse:
    message = (
        "Введите название или бренд от 1 до 120 символов."
        if field == "q"
        else "Укажите целое число от 1 до 50."
    )
    return JSONResponse({"code": "invalid_query", "field": field, "message": message}, 422)


@router.get(
    "/products",
    operation_id="search",
    summary="Найти продукты по названию или бренду",
    response_model=Search,
    responses={
        422: {"model": InvalidQuery, "description": "Ошибка ввода"},
        503: {"model": Error, "description": "Каталог временно недоступен"},
    },
)
def search(
    request: Request,
    q: Annotated[str, Query(description="Название, синоним или бренд", examples=["йогрт"])],
    limit: Annotated[int, Query(ge=1, le=50, description="Максимум карточек")] = 10,
) -> Search | JSONResponse:
    """Без сессии. От 1 до 120 символов после обрезки пробелов.
    КБЖУ указаны на 100 г. Если совпадений нет, items пуст.
    """
    q = q.strip()
    if not 1 <= len(q) <= 120 or not normalize(q):
        return invalid_query("q")
    engine: Engine = request.app.state.engine
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("SET LOCAL statement_timeout = '2500ms'")
            return Search(items=[product(row) for row in find_products(conn, q, limit)])
    except (OperationalError, TimeoutError):
        return JSONResponse(
            {"code": "catalog_unavailable", "message": "Каталог временно недоступен."}, 503
        )
