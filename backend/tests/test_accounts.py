"""Проверка переходов между гостем и аккаунтом через настоящий HTTP-контракт."""

import os
import secrets
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import Connection, event
from sqlalchemy.exc import OperationalError

from app.auth.sessions import digest
from tests.client import food

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(
        os.environ.get("PROTEIN_TEST_DB") != "1", reason="Нужна тестовая PostgreSQL"
    ),
]
ROOT = "/api/v1/"
SESSION = ROOT + "session"
REGISTER = ROOT + "register"
LOGIN = ROOT + "login"
DECIDE = ROOT + "guest-decision"
DAY = ROOT + "diary?date=2026-01-31"
ENTRIES = ROOT + "entries"
TRANSFER = {"action": "transfer"}
DISCARD = {"action": "discard", "confirmed": True}
COOKIE = "__Host-protein"


def credentials() -> dict[str, str]:
    return {"email": f"{uuid4().hex}@example.test", "password": secrets.token_urlsafe(24)}


async def test_registration(client: AsyncClient, db: Connection) -> None:
    data = credentials()
    assert (await client.post(REGISTER, json=data)).status_code == 401
    await client.post(SESSION)
    before = digest(client.cookies[COOKIE])
    item = (await client.post(ENTRIES, json=food(db))).json()
    response = await client.post(REGISTER, json=data)
    assert response.status_code == 201
    assert response.json()["mode"] == "account"
    assert data["password"] not in response.text
    assert before != digest(client.cookies[COOKIE])
    assert (
        db.exec_driver_sql(
            "SELECT count(*) FROM sessions WHERE token_digest=%s", (before,)
        ).scalar_one()
        == 0
    )
    assert db.exec_driver_sql(
        """SELECT password_hash LIKE '$argon2id$%%' FROM accounts
                                 WHERE email_key=%s""",
        (data["email"],),
    ).scalar_one()
    assert (await client.post(LOGIN, json=data)).status_code == 409
    assert (await client.post(REGISTER, json=data)).status_code == 409
    assert (await client.delete(SESSION)).status_code == 204
    await client.post(SESSION)
    assert (await client.get(DAY)).json()["entries"] == []
    data["email"] = " " + data["email"].upper() + " "
    assert (await client.post(REGISTER, json=data)).status_code == 409
    wrong = await client.post(LOGIN, json=data | {"password": secrets.token_urlsafe(20)})
    unknown = await client.post(LOGIN, json=credentials())
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert (await client.post(LOGIN, json=data)).json()["mode"] == "account"
    assert (await client.get(DAY)).json()["entries"] == [item]


async def pending(client: AsyncClient, db: Connection) -> None:
    data = credentials()
    await client.post(SESSION)
    yogurt = food(db)
    await client.post(ENTRIES, json=yogurt | {"grams": "50"})
    assert (await client.post(REGISTER, json=data)).status_code == 201
    await client.delete(SESSION)
    await client.post(SESSION)
    before = digest(client.cookies[COOKIE])
    await client.post(ENTRIES, json=yogurt)
    assert (await client.post(REGISTER, json=data)).status_code == 409
    assert (await client.get(DAY)).json()["total"]["kcal"] == "150"
    logged = (await client.post(LOGIN, json=data)).json()
    assert before != digest(client.cookies[COOKIE])
    assert logged["mode"] == "pending" and logged["guest_count"] == 1
    assert (await client.post(SESSION)).json() == logged
    assert (await client.post(ENTRIES, json=yogurt)).status_code == 409
    report = ROOT + "reports?from=2026-01-31&to=2026-01-31"
    assert (await client.get(report)).status_code == 409


@pytest.mark.parametrize("transfer", [True, False])
async def test_decision(client: AsyncClient, db: Connection, transfer: bool) -> None:
    await pending(client, db)
    for invalid in (
        {"action": "discard"},
        {"action": "discard", "confirmed": False},
        {"action": "discard", "confirmed": 1},
        {"action": "transfer", "confirmed": True},
        {"action": "transfer", "diary_id": 1},
    ):
        assert (await client.post(DECIDE, json=invalid)).status_code == 422
    assert (await client.get(SESSION)).json()["guest_count"] == 1
    action, other = (TRANSFER, DISCARD) if transfer else (DISCARD, TRANSFER)
    for _ in range(2):
        result = (await client.post(DECIDE, json=action)).json()
        assert result["mode"] == "account" and result["guest_count"] == 0
        assert (await client.get(DAY)).json()["total"]["kcal"] == ("200" if transfer else "50")
        report = await client.get(ROOT + "reports?from=2026-01-31&to=2026-01-31")
        assert report.json()["total"]["kcal"] == ("200" if transfer else "50")
    assert (await client.post(DECIDE, json=other)).status_code == 409


async def test_rollback(client: AsyncClient, db: Connection) -> None:
    await pending(client, db)

    def fail_after_move(conn: Connection, cursor: object, sql: str, *args: object) -> None:
        if "UPDATE entries SET diary_id" in sql:
            raise OperationalError(None, None, Exception("internal"))

    event.listen(db, "after_cursor_execute", fail_after_move)
    try:
        assert (await client.post(DECIDE, json=TRANSFER)).status_code == 503
    finally:
        event.remove(db, "after_cursor_execute", fail_after_move)
    assert (await client.get(SESSION)).json()["guest_count"] == 1
    assert (await client.post(DECIDE, json=TRANSFER)).status_code == 200
    assert (await client.get(DAY)).json()["total"]["kcal"] == "200"


async def test_account_isolation(client: AsyncClient, db: Connection) -> None:
    await client.post(SESSION)
    await client.post(REGISTER, json=credentials())
    created = (await client.post(ENTRIES, json=food(db))).json()
    await client.delete(SESSION)
    await client.post(SESSION)
    await client.post(REGISTER, json=credentials())
    assert (await client.get(DAY)).json()["entries"] == []
    assert (await client.delete(ENTRIES + "/" + created["id"] + "?version=1")).status_code == 404
    db.exec_driver_sql(
        "UPDATE sessions SET expires_at=now() WHERE token_digest=%s",
        (digest(client.cookies[COOKIE]),),
    )
    assert (await client.get(DAY)).status_code == 401


async def test_all_days(client: AsyncClient, db: Connection) -> None:
    data = credentials()
    await client.post(SESSION)
    await client.post(REGISTER, json=data)
    await client.delete(SESSION)
    await client.post(SESSION)
    yogurt = food(db)
    days = ["2026-01-31", "2026-02-01"]
    items = []
    for day in days:
        items.append((await client.post(ENTRIES, json=yogurt | {"date": day})).json())
    assert (await client.post(LOGIN, json=data)).json()["guest_count"] == 2
    assert (await client.get(DAY)).status_code == 409
    assert (await client.post(DECIDE, json=TRANSFER)).status_code == 200
    await client.delete(SESSION)
    await client.post(SESSION)
    assert (await client.post(LOGIN, json=data)).json()["mode"] == "account"
    for item in items:
        response = await client.get(ROOT + "diary", params={"date": item["date"]})
        assert response.json()["entries"] == [item]


async def test_expired_pending(client: AsyncClient, db: Connection) -> None:
    await pending(client, db)
    db.exec_driver_sql(
        """
        UPDATE diaries SET guest_expires_at=now() WHERE id=(
            SELECT pending_guest_id FROM sessions WHERE token_digest=%s
        )
    """,
        (digest(client.cookies[COOKIE]),),
    )
    assert (await client.get(SESSION)).json()["mode"] == "account"
    assert (await client.post(DECIDE, json=TRANSFER)).status_code == 409
    assert (await client.get(DAY)).json()["total"]["kcal"] == "50"


async def test_input_limits(client: AsyncClient) -> None:
    await client.post(SESSION)
    data = credentials()
    for change in (
        {"email": "invalid"},
        {"password": secrets.token_hex(7)},
        {"password": " " * 16},
        {"password": secrets.token_hex(65)},
        {"diary_id": 1},
    ):
        response = await client.post(REGISTER, json=data | change)
        assert response.status_code == 422 and data["password"] not in response.text
    for _ in range(10):
        assert (await client.post(LOGIN, json=data)).status_code == 401
    assert (await client.post(LOGIN, json=data)).status_code == 429
