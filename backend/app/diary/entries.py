"""Дневник одной сессии. Вызывающий код управляет транзакцией и доступом."""

from dataclasses import asdict
from datetime import date as Date
from typing import Annotated, Literal, Self, TypedDict

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, RowMapping, text

from app.diary.errors import DiaryError
from app.diary.products import NutrientCache, snapshot
from app.nutrition import WEIGHT, ZERO, Nutrients, Values, decimal_string, grams, values

Meal = Literal["breakfast", "lunch", "dinner", "snack"]
Weight = Annotated[str, Field(pattern=WEIGHT, examples=["125.5"])]
Day = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$", examples=["2026-01-31"])]
Version = Annotated[int, Field(strict=True, ge=1, le=2147483647)]
Id = Annotated[str, Field(pattern=r"^[1-9][0-9]{0,18}$")]


class NewEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: Id
    product_revision: Version
    date: Day
    meal: Meal
    grams: Weight


class EditEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Version
    date: Day | None = None
    meal: Meal | None = None
    grams: Weight | None = None

    @model_validator(mode="after")
    def check_fields(self) -> Self:
        changes = self.model_fields_set - {"version"}
        if not changes or any(getattr(self, k) is None for k in changes):
            raise ValueError("Укажите дату, приём пищи или вес")
        return self


class Entry(TypedDict):
    id: str
    version: int
    product_id: str
    product_revision: int
    display_name: str
    date: Date
    meal: Meal
    grams: str
    per_100g: Values
    portion: Values


class Diary(TypedDict):
    date: Date
    entries: list[Entry]
    total: Values


def parse_day(day: str, field: str = "date") -> Date:
    try:
        return Date.fromisoformat(day)
    except ValueError as exc:
        raise DiaryError(422, "invalid_date", "Укажите существующую дату.", field) from exc


def identifier(value: str) -> int:
    number = int(value)
    if number > 9223372036854775807:
        raise DiaryError(422, "invalid_id", "Некорректный идентификатор.")
    return number


def entry(row: RowMapping) -> tuple[Entry, Nutrients]:
    nutrients = Nutrients.from_row(row)
    portion = nutrients.portion(row["grams"])
    return Entry(
        id=str(row["id"]),
        version=row["version"],
        product_id=str(row["product_id"]),
        product_revision=row["product_revision"],
        display_name=row["display_name"],
        date=row["eaten_on"],
        meal=row["meal"],
        grams=decimal_string(row["grams"]),
        per_100g=values(nutrients),
        portion=values(portion),
    ), portion


def read_day(conn: Connection, owner: int, day: Date) -> Diary:
    """Суммировать точные порции из одного снимка данных, включая пустой день."""
    rows = conn.execute(
        text("""
        SELECT * FROM entries WHERE diary_id=:owner AND eaten_on=:day ORDER BY id
    """),
        {"owner": owner, "day": day},
    ).mappings()
    items = []
    total = ZERO
    for row in rows:
        item, portion = entry(row)
        items.append(item)
        total += portion
    return Diary(date=day, entries=items, total=values(total))


def add(conn: Connection, owner: int, data: NewEntry, cache: NutrientCache | None) -> Entry:
    day = parse_day(data.date)
    product = identifier(data.product_id)
    name, n = snapshot(conn, product, data.product_revision, cache)
    row = (
        conn.execute(
            text("""
        INSERT INTO entries (diary_id,product_id,product_revision,display_name,
                            eaten_on,meal,grams,kcal,protein,fat,carbs)
        VALUES (:owner,:product,:revision,:name,:day,:meal,:grams,:kcal,:protein,:fat,:carbs)
        RETURNING *
    """),
            dict(
                owner=owner,
                product=product,
                revision=data.product_revision,
                name=name,
                day=day,
                meal=data.meal,
                grams=grams(data.grams),
                **asdict(n),
            ),
        )
        .mappings()
        .one()
    )
    return entry(row)[0]


def check_version(conn: Connection, owner: int, key: int, version: int) -> None:
    actual = conn.execute(
        text("""
        SELECT version FROM entries WHERE diary_id=:owner AND id=:key FOR UPDATE
    """),
        {"owner": owner, "key": key},
    ).scalar_one_or_none()
    if actual is None:
        raise DiaryError(404, "entry_not_found", "Запись не найдена.")
    if actual != version:
        raise DiaryError(409, "entry_changed", "Запись уже изменена. Обновите дневник.")


def edit(conn: Connection, owner: int, key: int, data: EditEntry) -> Entry:
    check_version(conn, owner, key, data.version)
    row = (
        conn.execute(
            text("""
        UPDATE entries SET version=version+1, eaten_on=coalesce(:day,eaten_on),
               meal=coalesce(:meal,meal),grams=coalesce(:grams,grams)
        WHERE diary_id=:owner AND id=:key RETURNING *
    """),
            dict(
                owner=owner,
                key=key,
                day=parse_day(data.date) if data.date else None,
                meal=data.meal,
                grams=grams(data.grams) if data.grams else None,
            ),
        )
        .mappings()
        .one()
    )
    return entry(row)[0]


def remove(conn: Connection, owner: int, key: int, version: int) -> None:
    check_version(conn, owner, key, version)
    conn.execute(
        text("DELETE FROM entries WHERE diary_id=:owner AND id=:key"), dict(owner=owner, key=key)
    )
