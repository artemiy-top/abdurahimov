"""Общие проверки запросов и доступ к сессии в одной транзакции."""

from collections.abc import Iterator
from typing import Annotated, TypedDict

from fastapi import Depends, Header, Request, Response
from sqlalchemy import Connection, Engine
from sqlalchemy.exc import OperationalError, TimeoutError

from app.auth import sessions
from app.diary.errors import DiaryError


class Error(TypedDict):
    code: str
    message: str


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


def current(request: Request, conn: DB) -> sessions.Owner:
    token = request.cookies.get(cookie_name(request))
    result = sessions.lookup(
        conn,
        token,
        touch=request.url.path.startswith(("/api/v1/diary", "/api/v1/entries", "/api/v1/reports")),
    )
    if result is None:
        raise DiaryError(401, "session_expired", "Сессия завершена.")
    return result


Current = Annotated[sessions.Owner, Depends(current, scope="function")]
