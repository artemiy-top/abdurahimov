"""Серверные сессии и очистка просроченных данных."""

import asyncio
import logging
import secrets
from collections import OrderedDict, deque
from datetime import datetime
from hashlib import sha256
from threading import Lock
from time import monotonic
from typing import NamedTuple

from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.diary.errors import DiaryError


class Owner(NamedTuple):
    diary: int
    expires: datetime
    key: bytes
    account: int | None = None
    pending: int | None = None
    decision: str | None = None


class RateLimit:
    """Скользящее окно для операций в пределах процесса."""

    def __init__(self, maximum: int = 30) -> None:
        self.maximum = maximum
        self.clients: OrderedDict[str, deque[float]] = OrderedDict()
        self.lock = Lock()

    def check(self, client: str) -> None:
        with self.lock:
            now = monotonic()
            recent = self.clients.setdefault(client, deque())
            self.clients.move_to_end(client)
            if len(self.clients) > 4096:
                self.clients.popitem(last=False)
            while recent and recent[0] <= now - 60:
                recent.popleft()
            if len(recent) >= self.maximum:
                raise DiaryError(429, "rate_limited", "Слишком много запросов. Подождите минуту.")
            recent.append(now)


def digest(token: str) -> bytes:
    return sha256(token.encode()).digest()


def create(conn: Connection) -> tuple[Owner, str]:
    token = secrets.token_urlsafe(32)
    row = conn.execute(
        text("""
        WITH created AS (
          INSERT INTO diaries(guest_expires_at)
          VALUES(clock_timestamp()+interval '24 hours') RETURNING id,guest_expires_at
        )
        INSERT INTO sessions(token_digest,diary_id,expires_at)
        SELECT :digest,id,guest_expires_at FROM created RETURNING diary_id,expires_at
    """),
        {"digest": digest(token)},
    ).one()
    return Owner(row.diary_id, row.expires_at, digest(token)), token


def lookup(conn: Connection, token: str | None, *, touch: bool = False) -> Owner | None:
    """Блокировать дневники по id, затем перечитать сессию после возможной смены владельца."""
    if not token:
        return None
    key = digest(token)
    params = {"key": key}
    locked = set(
        conn.execute(
            text("""
        SELECT d.id FROM sessions s JOIN diaries d ON d.id IN (s.diary_id,s.pending_guest_id)
        WHERE s.token_digest=:key ORDER BY d.id FOR UPDATE OF d
    """),
            params,
        ).scalars()
    )
    if not locked:
        return None
    row = conn.execute(
        text("""
        SELECT s.diary_id, s.expires_at, d.account_id, s.decision,
               CASE WHEN g.account_id IS NULL AND g.guest_expires_at>clock_timestamp()
                    THEN g.id END AS pending
        FROM sessions s JOIN diaries d ON d.id=s.diary_id
        LEFT JOIN diaries g ON g.id=s.pending_guest_id
        WHERE s.token_digest=:key AND s.expires_at>clock_timestamp()
          AND (d.account_id IS NOT NULL OR d.guest_expires_at>clock_timestamp())
        FOR UPDATE OF s
    """),
        params,
    ).one_or_none()
    if row is None or row.diary_id not in locked or (row.pending and row.pending not in locked):
        return None
    expires = row.expires_at
    if touch and row.account_id is None:
        expires = conn.execute(
            text("""
            WITH renewed AS (
                UPDATE diaries SET guest_expires_at=clock_timestamp()+interval '24 hours'
                WHERE id=:owner AND account_id IS NULL RETURNING guest_expires_at
            )
            UPDATE sessions SET expires_at=renewed.guest_expires_at FROM renewed
            WHERE token_digest=:key AND diary_id=:owner RETURNING expires_at
        """),
            {"key": key, "owner": row.diary_id},
        ).scalar_one()
    return Owner(row.diary_id, expires, key, row.account_id, row.pending, row.decision)


def revoke(conn: Connection, owner: Owner) -> None:
    conn.execute(
        text("DELETE FROM sessions WHERE token_digest=:key AND diary_id=:id"),
        {"key": owner.key, "id": owner.diary},
    )


def authenticate(
    conn: Connection, guest: Owner, account: int, diary: int, pending: int | None = None
) -> tuple[Owner, str]:
    """Заменить гостевой токен. У аккаунта фиксированный срок, без продления чтением."""
    revoke(conn, guest)
    token = secrets.token_urlsafe(32)
    key = digest(token)
    expires = conn.execute(
        text("""
        INSERT INTO sessions(token_digest,diary_id,pending_guest_id,expires_at)
        VALUES (:key,:id,:pending,clock_timestamp()+interval '24 hours') RETURNING expires_at
    """),
        {"key": key, "id": diary, "pending": pending},
    ).scalar_one()
    return Owner(diary, expires, key, account, pending), token


def cleanup(conn: Connection) -> int:
    """Обрабатывать только просроченных гостей, пропуская занятые дневники."""
    return conn.exec_driver_sql("""
            WITH expired AS (
                SELECT id FROM diaries WHERE account_id IS NULL AND guest_expires_at<=now()
                ORDER BY guest_expires_at LIMIT 200 FOR UPDATE SKIP LOCKED
            )
            DELETE FROM diaries d USING expired e
            WHERE d.id=e.id AND d.account_id IS NULL AND d.guest_expires_at<=now()
        """).rowcount


def cleanup_batch(engine: Engine) -> int:
    with engine.begin() as conn:
        conn.exec_driver_sql("SET LOCAL statement_timeout = '5s'")
        guests = cleanup(conn)
        expired = conn.exec_driver_sql("""
            DELETE FROM sessions WHERE token_digest IN (
                SELECT token_digest FROM sessions WHERE expires_at<=now()
                ORDER BY expires_at LIMIT 200 FOR UPDATE SKIP LOCKED
            )
        """).rowcount
        return max(guests, expired)


async def cleanup_loop(engine: Engine, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            count = await asyncio.to_thread(cleanup_batch, engine)
        except SQLAlchemyError:
            logging.getLogger(__name__).warning("Не удалось очистить истёкшие гостевые дневники")
            count = 0
        try:
            await asyncio.wait_for(stop.wait(), 1 if count == 200 else 900)
        except TimeoutError:
            continue
