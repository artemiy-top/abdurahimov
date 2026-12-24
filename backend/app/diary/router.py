"""Операции только со своим дневником."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.auth.access import DB, Current, Error
from app.auth.sessions import Owner as SessionOwner
from app.diary import entries
from app.diary.entries import Day, Diary, EditEntry, Entry, Id, NewEntry, identifier, parse_day
from app.diary.errors import DiaryError
from app.diary.reports import Report, read_report

router = APIRouter(
    prefix="/api/v1",
    tags=["Дневник"],
    responses={
        401: {"model": Error, "description": "Нет действующей сессии"},
        403: {"model": Error, "description": "Недопустимый источник изменения"},
        422: {"model": Error, "description": "Ошибка ввода"},
        503: {"model": Error, "description": "База временно недоступна"},
    },
)
conflicts: dict[int | str, dict[str, object]] = {
    404: {"model": Error, "description": "Запись или продукт не найдены"},
    409: {"model": Error, "description": "Изменилась версия записи или продукта"},
}


def active(owner: Current) -> SessionOwner:
    if owner.pending is not None:
        raise DiaryError(
            409, "decision_pending", "Сначала решите, что сделать с гостевыми записями."
        )
    return owner


Owner = Annotated[SessionOwner, Depends(active, scope="function")]


@router.get(
    "/diary",
    operation_id="diary",
    responses={409: {"model": Error, "description": "Нужно принять решение о гостевых записях"}},
)
def diary(date: Day, owner: Owner, conn: DB) -> Diary:
    """Прочитать порции и точные суммы за календарную дату, без сдвига часового пояса."""
    return entries.read_day(conn, owner.diary, parse_day(date))


@router.get(
    "/reports",
    operation_id="report",
    summary="Получить отчёт по дням",
    responses={409: {"model": Error, "description": "Нужно принять решение о гостевых записях"}},
)
def report(
    owner: Owner,
    conn: DB,
    start: Annotated[Day, Query(alias="from", description="Первый день", examples=["2026-01-31"])],
    end: Annotated[Day, Query(alias="to", description="Последний день", examples=["2026-02-01"])],
) -> Report:
    """До 366 календарных дней включительно. Дни без записей содержат нули.
    Итог КБЖУ вычисляется до округления. Обратный или слишком длинный период даёт 422.
    """
    return read_report(conn, owner.diary, parse_day(start, "from"), parse_day(end, "to"))


@router.post("/entries", operation_id="createEntry", status_code=201, responses=conflicts)
def create_entry(data: NewEntry, request: Request, owner: Owner, conn: DB) -> Entry:
    """Сохранить вес в граммах и снимок КБЖУ выбранной ревизии продукта."""
    return entries.add(conn, owner.diary, data, request.app.state.nutrients)


@router.patch("/entries/{id}", operation_id="editEntry", responses=conflicts)
def edit_entry(id: Id, data: EditEntry, owner: Owner, conn: DB) -> Entry:
    """Изменить вес, дату или приём пищи, сохранив исходный снимок."""
    return entries.edit(conn, owner.diary, identifier(id), data)


@router.delete("/entries/{id}", operation_id="deleteEntry", status_code=204, responses=conflicts)
def delete_entry(
    id: Id, version: Annotated[int, Query(ge=1, le=2147483647)], owner: Owner, conn: DB
) -> None:
    """Удалить только указанную версию записи."""
    entries.remove(conn, owner.diary, identifier(id), version)
