"""Сверка отчётов с сохранёнными порциями и сценарием MVP."""

import os

import pytest
from httpx import AsyncClient
from sqlalchemy import Connection

from tests.client import food

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(
        os.environ.get("PROTEIN_TEST_DB") != "1", reason="Нужна тестовая PostgreSQL"
    ),
]
API = "/api/v1/"
SESSION = API + "session"
ENTRIES = API + "entries"
REPORT = API + "reports"
ZERO = dict(kcal="0", protein="0", fat="0", carbs="0")


def period(start: str, end: str) -> dict[str, str]:
    return {"from": start, "to": end}


async def test_mvp(client: AsyncClient, db: Connection) -> None:
    await client.post(SESSION)
    yogurt = food(db)
    for data in [yogurt, food(db, True), yogurt | {"date": "2026-02-01", "grams": "50"}]:
        assert (await client.post(ENTRIES, json=data)).status_code == 201
    result = await client.get(REPORT, params=period("2026-01-01", "2026-01-31"))
    assert result.status_code == 200 and result.headers["cache-control"] == "no-store"
    days = result.json()["days"]
    total = dict(kcal="300", protein="13.5", fat="12", carbs="34.5")
    assert len(days) == 31 and days[0] == {"date": "2026-01-01", "total": ZERO}
    assert days[-1]["total"] == result.json()["total"] == total
    span = period("2026-01-31", "2026-02-01")
    report = (await client.get(REPORT, params=span)).json()
    assert report == span | {
        "total": dict(kcal="350", protein="15.5", fat="14", carbs="40.5"),
        "days": [
            days[-1],
            {"date": "2026-02-01", "total": dict(kcal="50", protein="2", fat="2", carbs="6")},
        ],
    }
    week = (await client.get(REPORT, params=period("2026-01-26", "2026-02-01"))).json()
    assert week["total"] == report["total"] and len(week["days"]) == 7


async def test_snapshot_and_edits(client: AsyncClient, db: Connection) -> None:
    await client.post(SESSION)
    yogurt = food(db)
    db.exec_driver_sql("UPDATE products SET kcal=0.00001 WHERE id=%s", (yogurt["product_id"],))
    first = (await client.post(ENTRIES, json=yogurt | {"grams": "0.001"})).json()
    await client.post(ENTRIES, json=yogurt | {"grams": "0.001"})
    db.exec_driver_sql(
        "UPDATE products SET active=false,kcal=10,revision=2 WHERE id=%s", (yogurt["product_id"],)
    )
    day = "2026-01-31"
    params = period(day, day)
    result = (await client.get(REPORT, params=params)).json()
    assert result["total"]["kcal"] == "0.0000000002"
    assert (
        result["total"] == (await client.get(API + "diary", params={"date": day})).json()["total"]
    )
    item = ENTRIES + "/" + first["id"]
    await client.patch(item, json={"date": "2026-02-01", "version": 1, "grams": "1"})
    assert (await client.get(REPORT, params=params)).json()["total"]["kcal"] == "0.0000000001"
    both = period(day, "2026-02-01")
    assert (await client.get(REPORT, params=both)).json()["total"]["kcal"] == "0.0000001001"
    await client.delete(item + "?version=2")
    assert (await client.get(REPORT, params=both)).json()["days"][1]["total"] == ZERO


async def test_access(client: AsyncClient, db: Connection) -> None:
    params = period("2026-01-31", "2026-01-31")
    assert (await client.get(REPORT, params=params)).status_code == 401
    await client.post(SESSION)
    await client.post(ENTRIES, json=food(db))
    client.cookies.clear()
    await client.post(SESSION)
    assert (await client.get(REPORT, params=params)).json()["total"] == ZERO


async def test_leap_year(client: AsyncClient) -> None:
    await client.post(SESSION)
    data = (await client.get(REPORT, params=period("2028-01-01", "2028-12-31"))).json()
    assert len(data["days"]) == 366
    assert data["days"][59] == dict(date="2028-02-29", total=ZERO)
    assert data["total"] == ZERO


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"from": "2026-01-01"}, "to"),
        (period("2026-02-29", "2026-03-01"), "from"),
        (period("2026-01-01", "2026-13-01"), "to"),
        (period("2026-02-01", "2026-01-31"), "to"),
        (period("2028-01-01", "2029-01-01"), "to"),
        (period("20260101", "2026-01-31"), "from"),
    ],
)
async def test_invalid(client: AsyncClient, params: dict[str, str], field: str) -> None:
    await client.post(SESSION)
    response = await client.get(REPORT, params=params)
    assert response.status_code == 422 and response.json()["field"] == field
