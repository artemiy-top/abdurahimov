"""Управление сессиями. Секреты и номера дневников не возвращаются клиенту."""

from datetime import datetime
from typing import Literal, Self, TypedDict

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, StrictBool, model_validator
from sqlalchemy import Connection, text

from app.auth import accounts, sessions
from app.auth.access import DB, Current, Error, cookie_name
from app.auth.credentials import Credentials, Registration
from app.diary.errors import DiaryError


class Session(TypedDict):
    mode: Literal["guest", "account", "pending"]
    guest_count: int
    expires_at: datetime


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["transfer", "discard"]
    confirmed: StrictBool | None = None

    @model_validator(mode="after")
    def confirmation(self) -> Self:
        if self.action == "discard" and self.confirmed is not True:
            raise ValueError("Подтвердите удаление")
        if self.action == "transfer" and "confirmed" in self.model_fields_set:
            raise ValueError("Для переноса достаточно action")
        return self


router = APIRouter(
    prefix="/api/v1",
    tags=["Сессии и аккаунты"],
    responses={
        401: {"model": Error, "description": "Сессия истекла или неверные данные входа"},
        403: {"model": Error, "description": "Недопустимый источник изменения"},
        422: {"model": Error, "description": "Ошибка ввода"},
        503: {"model": Error, "description": "База временно недоступна"},
    },
)
auth_errors: dict[int | str, dict[str, object]] = {
    409: {"model": Error, "description": "Уже выполнен вход или email занят"},
    429: {"model": Error, "description": "Превышен лимит обращений"},
}


def session_info(conn: Connection, owner: sessions.Owner) -> Session:
    info = Session(
        mode="guest" if owner.account is None else "account",
        guest_count=0,
        expires_at=owner.expires,
    )
    if owner.pending is not None:
        info["mode"] = "pending"
        info["guest_count"] = conn.execute(
            text("SELECT count(*) FROM entries WHERE diary_id=:id"), {"id": owner.pending}
        ).scalar_one()
    return info


def set_cookie(request: Request, response: Response, token: str) -> None:
    name = cookie_name(request)
    response.set_cookie(name, token, httponly=True, secure=name == "__Host-protein", samesite="lax")


def client(request: Request) -> str:
    return request.client.host if request.client else "local"


@router.post(
    "/session",
    operation_id="openSession",
    responses={429: {"model": Error, "description": "Слишком много новых сессий"}},
)
def open_session(request: Request, response: Response, conn: DB) -> Session:
    """Вернуть текущую сессию без продления или создать гостевой дневник."""
    owner = sessions.lookup(conn, request.cookies.get(cookie_name(request)))
    if owner is None:
        request.app.state.creation_limit.check(client(request))
        owner, token = sessions.create(conn)
        set_cookie(request, response, token)
    return session_info(conn, owner)


@router.get("/session", operation_id="getSession")
def get_session(owner: Current, conn: DB) -> Session:
    """Проверить срок сессии и число ожидающих переноса записей без продления."""
    return session_info(conn, owner)


@router.delete("/session", operation_id="logout", status_code=204)
def logout(request: Request, response: Response, owner: Current, conn: DB) -> None:
    """Отозвать текущую сессию. Гостевой дневник будет очищен по сроку."""
    name = cookie_name(request)
    sessions.revoke(conn, owner)
    response.delete_cookie(name, secure=name == "__Host-protein", httponly=True)


def check_guest(request: Request, owner: sessions.Owner, email: str) -> None:
    if owner.account is not None:
        raise DiaryError(409, "already_authenticated", "Вход уже выполнен.")
    request.app.state.auth_limit.check(client(request))
    request.app.state.email_limit.check(sessions.digest(email).hex())


@router.post("/register", operation_id="register", status_code=201, responses=auth_errors)
def register(
    request: Request, response: Response, owner: Current, conn: DB, data: Registration
) -> Session:
    """Создать аккаунт и закрепить за ним гостевой дневник. Пароль от 15 до 128 символов."""
    check_guest(request, owner, data.email)
    result, token = accounts.register(conn, owner, data)
    set_cookie(request, response, token)
    return session_info(conn, result)


@router.post("/login", operation_id="login", responses=auth_errors)
def login(
    request: Request, response: Response, owner: Current, conn: DB, data: Credentials
) -> Session:
    """Войти из гостевой сессии. При наличии порций вернуть pending и их количество."""
    check_guest(request, owner, data.email)
    result, token = accounts.login(conn, owner, data)
    set_cookie(request, response, token)
    return session_info(conn, result)


@router.post(
    "/guest-decision",
    operation_id="resolveGuest",
    responses={409: {"model": Error, "description": "Решение принято или срок ожидания истёк"}},
)
def resolve_guest(data: Decision, owner: Current, conn: DB) -> Session:
    """Перенести записи (transfer) или удалить (discard с confirmed=true). Повтор безопасен."""
    return session_info(conn, accounts.resolve(conn, owner, data.action))
