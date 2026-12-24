from decimal import Decimal
from unittest.mock import patch

import pytest
from sqlalchemy.exc import TimeoutError

from app.main import create_app
from tests.client import api_client

pytestmark = pytest.mark.anyio
URL = "/api/v1/products"


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({}, "q"),
        ({"q": "   "}, "q"),
        ({"q": "%_"}, "q"),
        ({"q": "x" * 121}, "q"),
        ({"q": "x", "limit": "0"}, "limit"),
        ({"q": "x", "limit": "51"}, "limit"),
        ({"q": "x", "limit": "1.5"}, "limit"),
    ],
)
async def test_invalid_query(params: dict[str, str], field: str) -> None:
    with patch("app.main.create_db_engine") as factory:
        async with api_client(create_app()) as client:
            response = await client.get(URL, params=params)
            assert response.status_code == 422
            assert response.json()["field"] == field
            factory.return_value.connect.assert_not_called()


async def test_public_search() -> None:
    with patch("app.main.create_db_engine"), patch("app.catalog.router.find_products") as find:
        async with api_client(create_app()) as client:
            find.return_value = [
                dict(
                    id=3,
                    revision=1,
                    kind="basic",
                    original_name="Milk",
                    name_ru="Молоко",
                    brand=None,
                    source_key="1",
                    kcal=Decimal("65.00000"),
                    protein=Decimal("3.30"),
                    fat=Decimal("0.00000"),
                    carbs=Decimal("4.1"),
                )
            ]
            response = await client.get(URL, params={"q": " milk "})
            assert response.status_code == 200
            assert not response.cookies
            assert find.call_args.args[1:] == ("milk", 10)
            item = response.json()["items"][0]
            assert item["id"] == "3" and "source_key" not in item
            assert item["per_100g"] == {"kcal": "65", "protein": "3.3", "fat": "0", "carbs": "4.1"}
            find.return_value = []
            assert (await client.get(URL, params={"q": "x" * 120, "limit": 50})).json() == {
                "items": []
            }
            find.side_effect = TimeoutError("internal")
            response = await client.get(URL, params={"q": "milk"})
            assert response.status_code == 503 and "internal" not in response.text
