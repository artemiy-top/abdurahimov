"""Параллельные транзакции на изолированной копии схемы дневника."""

import os
import secrets
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Barrier
from typing import Literal
from uuid import uuid4

import pytest
from sqlalchemy import Connection, Engine

from app.auth.accounts import resolve
from app.auth.sessions import cleanup, digest, lookup
from app.database import create_db_engine
from app.diary.errors import DiaryError

pytestmark = pytest.mark.skipif(
    os.environ.get("PROTEIN_TEST_DB") != "1", reason="Нужна тестовая PostgreSQL"
)
SCHEMA = Path(__file__).parents[1] / "migrations/versions/0001_initial.sql"
type Action = Literal["transfer", "discard", "cleanup"]


@contextmanager
def transaction(engine: Engine, schema: str) -> Iterator[Connection]:
    with engine.begin() as conn:
        conn.exec_driver_sql(f"SET LOCAL search_path TO {schema}")
        conn.exec_driver_sql("SET LOCAL statement_timeout = '5s'")
        yield conn


@pytest.fixture
def pending() -> Iterator[tuple[Engine, str, str]]:
    engine = create_db_engine()
    schema = f"transfer_{uuid4().hex}"
    token = secrets.token_urlsafe(32)
    try:
        with transaction(engine, schema) as conn:
            sql = conn.exec_driver_sql
            sql(f"CREATE SCHEMA {schema}")
            sql(SCHEMA.read_text(encoding="utf-8"))
            sql("""
                INSERT INTO accounts(email_key,password_hash) VALUES ('fixture','invalid');
                INSERT INTO diaries(account_id,guest_expires_at)
                VALUES (1,NULL),(NULL,now()+interval '1 hour');
                INSERT INTO products(source,source_key,source_record,release_tag,kind,
                                     original_name,kcal,protein,fat,carbs)
                VALUES ('test','1','42','v1','basic','Йогурт',100,4,4,12);
                INSERT INTO entries(diary_id,product_id,product_revision,display_name,
                                    eaten_on,meal,grams,kcal,protein,fat,carbs)
                VALUES (1,1,1,'Йогурт','2026-01-31','breakfast',50,100,4,4,12),
                       (2,1,1,'Йогурт','2026-01-31','breakfast',150,100,4,4,12)
            """)
            sql(
                """INSERT INTO sessions(token_digest,diary_id,pending_guest_id,expires_at)
                   VALUES (%s,1,2,now()+interval '1 hour')""",
                (digest(token),),
            )
        try:
            yield engine, schema, token
        finally:
            with transaction(engine, schema) as conn:
                conn.exec_driver_sql(
                    "DROP TABLE entries,product_terms,products,sessions,diaries,accounts"
                )
                conn.exec_driver_sql(f"DROP SCHEMA {schema}")
    finally:
        engine.dispose()


@pytest.mark.parametrize("other", ["transfer", "discard", "cleanup"])
def test_concurrent_resolution(pending: tuple[Engine, str, str], other: Action) -> None:
    engine, schema, token = pending
    ready = Barrier(2, timeout=5)
    if other == "cleanup":
        with transaction(engine, schema) as conn:
            conn.exec_driver_sql("UPDATE diaries SET guest_expires_at=now() WHERE id=2")

    def run(action: Action) -> str:
        try:
            with transaction(engine, schema) as conn:
                ready.wait()
                if action == "cleanup":
                    cleanup(conn)
                    return "cleanup"
                owner = lookup(conn, token)
                assert owner is not None
                result = resolve(conn, owner, action)
                assert result.pending is None and result.decision == action
                return action
        except DiaryError as exc:
            assert exc.status == 409
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(run, "transfer")
        second = pool.submit(run, other)
        outcomes = (first.result(), second.result())

    if other == "transfer":
        assert outcomes == ("transfer", "transfer")
        decision = "transfer"
    elif other == "discard":
        assert outcomes in (("transfer", "conflict"), ("conflict", "discard"))
        decision = "transfer" if "transfer" in outcomes else "discard"
    else:
        assert outcomes == ("conflict", "cleanup")
        decision = None

    with transaction(engine, schema) as conn:
        if other == "cleanup":
            # SKIP LOCKED мог пропустить дневник, пока с ним работал первый запрос.
            cleanup(conn)
        owner = lookup(conn, token)
        assert owner is not None and owner.pending is None and owner.decision == decision
        assert owner.account == owner.diary == 1
        assert conn.exec_driver_sql("SELECT id,account_id FROM diaries").all() == [(1, 1)]
        entries = conn.exec_driver_sql("SELECT diary_id,grams FROM entries ORDER BY id").all()
        assert entries == ([(1, 50), (1, 150)] if decision == "transfer" else [(1, 50)])
