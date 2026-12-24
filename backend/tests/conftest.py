from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import Connection

from app.database import create_db_engine
from app.main import create_app


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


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
