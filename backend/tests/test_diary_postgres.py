"""HTTP поверх настоящей PostgreSQL. Внешняя транзакция откатывает тестовые данные."""

import os
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import Connection

from app.database import create_db_engine
from app.diary.guest import cleanup
from app.main import create_app

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(
        os.environ.get("PROTEIN_TEST_DB") != "1", reason="Нужна тестовая PostgreSQL"
    ),
]
ROOT = "/api/v1/"
SESSION = ROOT + "session"
ENTRIES = ROOT + "entries"
DAY = ROOT + "diary?date=2026-01-31"
HEADERS = {"Origin": "https://test", "X-Protein-Request": "1"}


@pytest.fixture
def db() -> Iterator[Connection]:
    engine = create_db_engine()
    try:
        with engine.connect() as conn:
            conn.begin()
            yield conn
    finally:
        engine.dispose()


@pytest.fixture
async def client(db: Connection) -> AsyncIterator[AsyncClient]:
    @contextmanager
    def begin() -> Iterator[Connection]:
        with db.begin_nested():
            yield db

    app = create_app()
    with patch("app.main.create_db_engine") as factory:
        factory.return_value.begin.side_effect = begin
        async with (
            app.router.lifespan_context(app),
            AsyncClient(
                transport=ASGITransport(app=app), base_url="https://test", headers=HEADERS
            ) as api,
        ):
            yield api


def food(db: Connection, porridge: bool = False) -> dict[str, object]:
    data = ("Каша", 200, 10, 8, 22) if porridge else ("Йогурт", 100, 4, 4, 12)
    key = db.exec_driver_sql(
        """
        INSERT INTO products(source,source_key,source_record,release_tag,kind,original_name,
                             brand,kcal,protein,fat,carbs)
        VALUES ('test',gen_random_uuid()::text,'42','v1','branded',%s,'Пример',%s,%s,%s,%s)
        RETURNING id
    """,
        data,
    ).scalar_one()
    return dict(
        product_id=str(key),
        product_revision=1,
        date="2026-01-31",
        meal="breakfast",
        grams="75" if porridge else "150",
    )


async def test_mvp(client: AsyncClient, db: Connection) -> None:
    await client.post(SESSION)
    assert (await client.get(DAY)).json()["total"]["kcal"] == "0"
    yogurt = food(db)
    first = await client.post(ENTRIES, json=yogurt)
    assert first.status_code == 201
    assert first.json()["portion"] == dict(kcal="150", protein="6", fat="6", carbs="18")
    assert first.json()["display_name"] == "Йогурт · Пример"
    second = (await client.post(ENTRIES, json=food(db, True))).json()
    path = ENTRIES + "/" + second["id"]
    assert (await client.get(DAY)).json()["total"] == dict(
        kcal="300", protein="13.5", fat="12", carbs="34.5"
    )
    changed = await client.patch(path, json={"version": 1, "grams": "50"})
    assert changed.json()["version"] == 2
    assert (await client.get(DAY)).json()["total"] == dict(
        kcal="250", protein="11", fat="10", carbs="29"
    )
    assert (await client.patch(path, json={"version": 1, "grams": "200"})).status_code == 409
    assert (await client.delete(path + "?version=1")).status_code == 409
    assert (
        await client.patch(path, json={"version": 2, "meal": "snack", "date": "2028-02-29"})
    ).status_code == 200
    assert (await client.get(DAY)).json()["total"]["kcal"] == "150"
    leap = ROOT + "diary?date=2028-02-29"
    assert (await client.get(leap)).json()["total"]["kcal"] == "100"
    assert (await client.delete(path + "?version=3")).status_code == 204
    assert (await client.get(leap)).json()["entries"] == []


async def test_snapshot(client: AsyncClient, db: Connection) -> None:
    await client.post(SESSION)
    data = food(db)
    original = (await client.post(ENTRIES, json=data)).json()
    db.exec_driver_sql("UPDATE products SET kcal=200,revision=2 WHERE id=%s", (data["product_id"],))
    assert (await client.post(ENTRIES, json=data)).status_code == 409
    data["product_revision"] = 2
    assert (await client.post(ENTRIES, json=data)).json()["portion"]["kcal"] == "300"
    db.exec_driver_sql("UPDATE products SET active=false WHERE id=%s", (data["product_id"],))
    assert (await client.post(ENTRIES, json=data)).status_code == 409
    changed = await client.patch(
        ENTRIES + "/" + original["id"], json={"version": 1, "grams": "125.5"}
    )
    assert changed.json()["portion"]["kcal"] == "125.5"
    assert (await client.get(DAY)).json()["total"]["kcal"] == "425.5"


async def test_validation(client: AsyncClient, db: Connection) -> None:
    await client.post(SESSION)
    data = food(db)
    for extra in (
        {"grams": "0"},
        {"grams": "1.5555"},
        {"grams": True},
        {"date": "2026-02-29"},
        {"diary_id": "1"},
        {"product_id": "9999999999999999999"},
        {"meal": "other"},
    ):
        response = await client.post(ENTRIES, json=data | extra)
        assert response.status_code == 422
    for changes in (
        {"version": 1},
        {"version": 1, "grams": None},
        {"version": 1, "product_id": "1"},
    ):
        assert (await client.patch(ENTRIES + "/1", json=changes)).status_code == 422
    assert (await client.get(DAY)).json()["entries"] == []


async def test_private(client: AsyncClient, db: Connection) -> None:
    assert (await client.get(DAY)).status_code == 401
    assert (await client.post(SESSION, headers={"Origin": "https://other"})).status_code == 403
    assert (await client.post(SESSION, headers={"X-Protein-Request": ""})).status_code == 403
    opened = await client.post(SESSION)
    assert opened.status_code == 200
    cookie = opened.headers["set-cookie"]
    assert all(
        v in cookie for v in ("__Host-protein=", "Secure", "HttpOnly", "SameSite=lax", "Path=/")
    )
    assert "Max-Age" not in cookie and "expires=" not in cookie
    assert (
        (await client.post(SESSION)).json() == opened.json() == (await client.get(SESSION)).json()
    )
    item = (await client.post(ENTRIES, json=food(db))).json()
    client.cookies.clear()
    await client.post(SESSION)
    result = await client.get(DAY)
    assert result.headers["cache-control"] == "no-store" and not result.json()["entries"]
    path = ENTRIES + "/" + item["id"]
    assert (await client.patch(path, json={"version": 1, "grams": "1"})).status_code == 404
    assert (await client.delete(path + "?version=1")).status_code == 404
    assert (await client.delete(SESSION)).status_code == 204
    assert (await client.get(DAY)).status_code == 401


async def test_expiry(client: AsyncClient, db: Connection) -> None:
    await client.post(SESSION)
    item = (await client.post(ENTRIES, json=food(db))).json()
    db.exec_driver_sql(
        """UPDATE diaries SET guest_expires_at=now()-interval '1 minute'
        WHERE id=(SELECT diary_id FROM entries WHERE id=%s)""",
        (item["id"],),
    )
    assert (await client.get(DAY)).status_code == 401
    assert cleanup(db) >= 1
    assert (
        db.exec_driver_sql("SELECT count(*) FROM entries WHERE id=%s", (item["id"],)).scalar_one()
        == 0
    )
