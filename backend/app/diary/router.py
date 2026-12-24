"""Гостевая сессия и операции только со своим дневником."""

from collections.abc import Iterator
from datetime import datetime
from typing import Annotated, Literal, TypedDict

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import OperationalError, TimeoutError

from app.diary import entries, guest
from app.diary.entries import Day, Diary, EditEntry, Entry, Id, NewEntry, identifier, parse_day
from app.diary.errors import DiaryError


class Session(TypedDict):
    mode: Literal["guest"]
    guest_count: int
    expires_at: datetime


class Error(TypedDict):
    code: str
    message: str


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


def cookie_name(request: Request) -> str:
    if request.url.scheme == "http" and request.url.hostname in {"localhost", "127.0.0.1", "::1"}:
        return "protein-local"
    return "__Host-protein"


def transaction(
    request: Request,
    response: Response,
    x_protein_request: Annotated[
        str | None, Header(description="Для изменений передайте 1", examples=["1"])
    ] = None,
) -> Iterator[Connection]:
    response.headers["Cache-Control"] = "no-store"
    if request.method != "GET":
        scheme = "http" if cookie_name(request) == "protein-local" else "https"
        origin = f"{scheme}://{request.url.netloc}"
        if request.headers.get("origin") != origin or x_protein_request != "1":
            raise DiaryError(403, "invalid_origin", "Откройте дневник на сайте Protein.")
    engine: Engine = request.app.state.engine
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("SET LOCAL statement_timeout = '3500ms'")
            yield conn
    except (OperationalError, TimeoutError) as exc:
        raise DiaryError(503, "unavailable", "Дневник временно недоступен.") from exc


DB = Annotated[Connection, Depends(transaction, scope="function")]


def current(request: Request, conn: DB) -> guest.Guest:
    token = request.cookies.get(cookie_name(request))
    result = guest.lookup(conn, token, touch=request.url.path != "/api/v1/session")
    if result is None:
        raise DiaryError(401, "session_expired", "Гостевая сессия завершена.")
    return result


Owner = Annotated[guest.Guest, Depends(current, scope="function")]


def session_info(owner: guest.Guest) -> Session:
    return Session(mode="guest", guest_count=0, expires_at=owner.expires)


@router.post(
    "/session",
    operation_id="openSession",
    responses={429: {"model": Error, "description": "Слишком много новых сессий"}},
)
def open_session(request: Request, response: Response, conn: DB) -> Session:
    """Открыть гостевой дневник или вернуть действующую сессию без продления.
    Для всех изменений обязательны Origin сайта и X-Protein-Request со значением 1.
    """
    name = cookie_name(request)
    owner = guest.lookup(conn, request.cookies.get(name))
    if owner is None:
        request.app.state.creation_limit.check(request.client.host if request.client else "local")
        owner, token = guest.create(conn)
        response.set_cookie(
            name, token, httponly=True, secure=name == "__Host-protein", samesite="lax"
        )
    return session_info(owner)


@router.get("/session", operation_id="getSession")
def get_session(owner: Owner) -> Session:
    """Проверить срок сессии без продления."""
    return session_info(owner)


@router.delete("/session", operation_id="logout", status_code=204)
def logout(request: Request, response: Response, owner: Owner, conn: DB) -> None:
    """Отозвать сессию. Гостевой дневник будет очищен по сроку."""
    name = cookie_name(request)
    conn.execute(
        text("DELETE FROM sessions WHERE token_digest=:digest AND diary_id=:owner"),
        {"digest": guest.digest(request.cookies[name]), "owner": owner.diary},
    )
    response.delete_cookie(name, secure=name == "__Host-protein", httponly=True)


@router.get("/diary", operation_id="diary")
def diary(date: Day, owner: Owner, conn: DB) -> Diary:
    """Прочитать порции и точные суммы за календарную дату, без сдвига часового пояса."""
    return entries.read_day(conn, owner.diary, parse_day(date))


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
