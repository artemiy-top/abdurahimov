"""Приватный дневник гостя. В базе остаётся только дайджест случайного токена."""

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


class Guest(NamedTuple):
    diary: int
    expires: datetime


class CreationLimit:
    """Скользящее окно для новых дневников в пределах процесса."""

    def __init__(self) -> None:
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
            if len(recent) >= 30:
                raise DiaryError(
                    429, "rate_limited", "Слишком много новых сессий. Подождите минуту."
                )
            recent.append(now)


def digest(token: str) -> bytes:
    return sha256(token.encode()).digest()


def create(conn: Connection) -> tuple[Guest, str]:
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
    return Guest(row.diary_id, row.expires_at), token


def lookup(conn: Connection, token: str | None, *, touch: bool = False) -> Guest | None:
    """Сначала блокируем дневник, затем проверяем сессию и оба срока после ожидания."""
    if not token:
        return None
    params = {"digest": digest(token)}
    owner = conn.execute(
        text("""
        SELECT d.id FROM diaries d JOIN sessions s ON s.diary_id=d.id
        WHERE s.token_digest=:digest AND d.account_id IS NULL
        FOR UPDATE OF d
    """),
        params,
    ).scalar_one_or_none()
    if owner is None:
        return None
    args = {"digest": params["digest"], "owner": owner}
    expires = conn.execute(
        text("""
        SELECT least(s.expires_at,d.guest_expires_at) FROM sessions s
        JOIN diaries d ON d.id=s.diary_id
        WHERE s.token_digest=:digest AND d.id=:owner AND d.account_id IS NULL
          AND least(s.expires_at,d.guest_expires_at)>clock_timestamp()
        FOR UPDATE OF s
    """),
        args,
    ).scalar_one_or_none()
    if expires is None:
        return None
    if touch:
        expires = conn.execute(
            text("""
            WITH renewed AS (
                UPDATE diaries SET guest_expires_at=clock_timestamp()+interval '24 hours'
                WHERE id=:owner AND account_id IS NULL RETURNING guest_expires_at
            )
            UPDATE sessions SET expires_at=renewed.guest_expires_at FROM renewed
            WHERE token_digest=:digest AND diary_id=:owner RETURNING expires_at
        """),
            args,
        ).scalar_one()
    return Guest(owner, expires)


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
        return cleanup(conn)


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
