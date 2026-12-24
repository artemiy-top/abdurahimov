"""Транзакционные переходы от гостевого дневника к аккаунту."""

from typing import Literal

from sqlalchemy import Connection, text

from app.auth.credentials import HASHER, Credentials, Registration, matches
from app.auth.sessions import Owner, authenticate
from app.diary.errors import DiaryError


def register(conn: Connection, owner: Owner, data: Registration) -> tuple[Owner, str]:
    """Закрепить существующий гостевой дневник за новым аккаунтом без копирования."""
    encoded = HASHER.hash(data.password.get_secret_value())
    account = conn.execute(
        text("""
        INSERT INTO accounts(email_key,password_hash) VALUES (:email,:encoded)
        ON CONFLICT(email_key) DO NOTHING RETURNING id
    """),
        {"email": data.email, "encoded": encoded},
    ).scalar_one_or_none()
    if account is None:
        raise DiaryError(409, "email_taken", "Адрес уже зарегистрирован.", "email")
    conn.execute(
        text("""
        UPDATE diaries SET account_id=:account,guest_expires_at=NULL
        WHERE id=:diary AND account_id IS NULL RETURNING id
    """),
        {"account": account, "diary": owner.diary},
    ).scalar_one()
    return authenticate(conn, owner, account, owner.diary)


def login(conn: Connection, owner: Owner, data: Credentials) -> tuple[Owner, str]:
    row = conn.execute(
        text("""
        SELECT a.id,a.password_hash,d.id AS diary FROM accounts a
        JOIN diaries d ON d.account_id=a.id WHERE a.email_key=:email
    """),
        {"email": data.email},
    ).one_or_none()
    if not matches(row.password_hash if row else None, data.password) or row is None:
        raise DiaryError(401, "invalid_credentials", "Неверный email или пароль.")
    if HASHER.check_needs_rehash(row.password_hash):
        conn.execute(
            text("UPDATE accounts SET password_hash=:encoded WHERE id=:id"),
            {"encoded": HASHER.hash(data.password.get_secret_value()), "id": row.id},
        )
    filled = conn.execute(
        text("SELECT EXISTS(SELECT FROM entries WHERE diary_id=:id)"), {"id": owner.diary}
    ).scalar_one()
    result = authenticate(conn, owner, row.id, row.diary, owner.diary if filled else None)
    if not filled:
        conn.execute(
            text("DELETE FROM diaries WHERE id=:id AND account_id IS NULL"), {"id": owner.diary}
        )
    return result


def resolve(conn: Connection, owner: Owner, action: Literal["transfer", "discard"]) -> Owner:
    """Применять решение только после блокировок и перечитывания сессии в lookup."""
    if owner.decision == action:
        return owner
    if owner.account is None or owner.pending is None:
        raise DiaryError(
            409, "decision_conflict", "Нет ожидающего дневника или решение уже принято."
        )
    params = {"id": owner.diary, "guest": owner.pending, "key": owner.key, "action": action}
    saved = conn.execute(
        text("""
        UPDATE sessions SET decision=:action,pending_guest_id=NULL
        WHERE token_digest=:key AND diary_id=:id AND decision IS NULL AND pending_guest_id=:guest
          AND EXISTS (SELECT FROM diaries WHERE id=:guest AND account_id IS NULL
                      AND guest_expires_at>clock_timestamp())
        RETURNING diary_id
    """),
        params,
    ).scalar_one_or_none()
    if saved is None:
        raise DiaryError(409, "decision_conflict", "Срок переноса истёк. Обновите дневник.")
    if action == "transfer":
        conn.execute(text("UPDATE entries SET diary_id=:id WHERE diary_id=:guest"), params)
    conn.execute(
        text("DELETE FROM diaries WHERE id=:guest AND account_id IS NULL RETURNING id"), params
    ).scalar_one()
    return owner._replace(pending=None, decision=action)
