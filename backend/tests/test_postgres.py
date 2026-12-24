"""Проверки на отдельной PostgreSQL после alembic upgrade head."""

import os
from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, inspect
from sqlalchemy.exc import IntegrityError

from app.database import create_db_engine
from app.main import create_app
from tests.client import api_client

pytestmark = pytest.mark.skipif(
    os.environ.get("PROTEIN_TEST_DB") != "1", reason="Нужна локальная тестовая PostgreSQL"
)


@pytest.fixture
def conn() -> Iterator[Connection]:
    """Откатить тестовые записи при закрытии соединения."""
    engine = create_db_engine()
    try:
        with engine.connect() as connection:
            yield connection
    finally:
        engine.dispose()


@pytest.mark.anyio
async def test_schema_and_health(conn: Connection) -> None:
    assert {"accounts", "diaries", "sessions", "products", "product_terms", "entries"} <= set(
        inspect(conn).get_table_names()
    )
    async with api_client(create_app()) as client:
        response = await client.get("/api/health")
        assert response.json() == {"ok": True, "db": {"status": "connected"}}


def test_guest_constraints_and_cleanup(conn: Connection) -> None:
    sql = conn.exec_driver_sql
    with pytest.raises(IntegrityError), conn.begin_nested():
        sql("INSERT INTO diaries DEFAULT VALUES")
    guest = sql("INSERT INTO diaries(guest_expires_at) VALUES (now()) RETURNING id").scalar_one()
    sql(
        "INSERT INTO sessions(token_digest, diary_id, expires_at) "
        "VALUES (gen_random_uuid()::text::bytea, %s, now())",
        (guest,),
    )
    sql("DELETE FROM diaries WHERE id = %s AND account_id IS NULL", (guest,))
    assert sql("SELECT count(*) FROM sessions WHERE diary_id = %s", (guest,)).scalar_one() == 0


def test_transfer_keeps_original_nutrients(conn: Connection) -> None:
    """Проверить связи таблиц при смене владельца и обновлении карточки."""
    sql = conn.exec_driver_sql
    owner = sql(
        "INSERT INTO accounts(email_key, password_hash) "
        "VALUES (gen_random_uuid()::text, 'invalid') RETURNING id"
    ).scalar_one()
    target = sql("INSERT INTO diaries(account_id) VALUES (%s) RETURNING id", (owner,)).scalar_one()
    guest = sql("INSERT INTO diaries(guest_expires_at) VALUES (now()) RETURNING id").scalar_one()
    sql(
        "INSERT INTO sessions(token_digest, diary_id, pending_guest_id, expires_at) "
        "VALUES (gen_random_uuid()::text::bytea, %s, %s, now())",
        (target, guest),
    )
    product = sql(
        "INSERT INTO products(source, source_key, source_record, release_tag, kind, "
        "original_name, kcal, protein, fat, carbs) "
        "VALUES ('test', gen_random_uuid()::text, '42', 'v1', 'basic', "
        "'Yogurt', 100, 4, 4, 12) RETURNING id"
    ).scalar_one()
    sql(
        "INSERT INTO entries(diary_id, product_id, product_revision, display_name, "
        "eaten_on, meal, grams, kcal, protein, fat, carbs) "
        "SELECT %s, id, revision, original_name, current_date, 'breakfast', 150, "
        "kcal, protein, fat, carbs FROM products WHERE id = %s",
        (guest, product),
    )
    sql("UPDATE products SET kcal = 120, revision = 2 WHERE id = %s", (product,))
    for expected in (1, 0):
        result = sql("UPDATE entries SET diary_id = %s WHERE diary_id = %s", (target, guest))
        assert result.rowcount == expected
    sql("DELETE FROM diaries WHERE id = %s AND account_id IS NULL", (guest,))
    assert (
        sql("SELECT pending_guest_id FROM sessions WHERE diary_id = %s", (target,)).scalar_one()
        is None
    )
    assert (
        sql(
            "SELECT sum(kcal * grams) / 100 FROM entries WHERE diary_id = %s", (target,)
        ).scalar_one()
        == 150
    )
