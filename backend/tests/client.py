from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import Connection


@asynccontextmanager
async def api_client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """Запустить lifespan приложения при запросах без сетевого сервера."""
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield client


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
