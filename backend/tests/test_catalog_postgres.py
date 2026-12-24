"""Тест импорта поверх временных копий таблиц без изменения каталога."""

import os
from collections.abc import Iterator
from dataclasses import replace
from decimal import Decimal

import pytest
from sqlalchemy import Connection

from app.catalog.benchmark import search
from app.catalog.importer import load_catalog
from app.catalog.model import Product
from app.catalog.search import find_products
from app.database import create_db_engine

pytestmark = pytest.mark.skipif(
    os.environ.get("PROTEIN_TEST_DB") != "1", reason="Нужна локальная тестовая PostgreSQL"
)

BASE = Product(
    "sr", "1", "42", "v1", "Yogurt", "", Decimal(100), Decimal(4), Decimal(4), Decimal(12)
)
DISH = replace(BASE, source="fndds", record="43", name="Soup")
BAR = replace(BASE, source="branded", record="44", name="Bar", brand="Example")
CATALOG = [BASE, DISH, BAR]
LABELS = {("sr", "1"): ("Йогурт", ["Натуральный йогурт"])}


@pytest.fixture
def catalog_db() -> Iterator[Connection]:
    engine = create_db_engine()
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("CREATE TEMP TABLE products (LIKE public.products INCLUDING ALL)")
            conn.exec_driver_sql(
                "CREATE TEMP TABLE product_terms (LIKE public.product_terms INCLUDING ALL)"
            )
            conn.exec_driver_sql("SET LOCAL search_path TO pg_temp")
            yield conn
    finally:
        engine.dispose()


def test_seed_only_empty(catalog_db: Connection) -> None:
    c = catalog_db
    assert load_catalog(c, CATALOG, LABELS, expected=3, if_empty=True) == (3, 0)
    c.exec_driver_sql("UPDATE products SET active=false,revision=2")
    # Даже отключённые позиции означают, что это уже не новая база.
    assert load_catalog(c, [], {}, if_empty=True) == (0, 0)
    assert (
        c.exec_driver_sql(
            "SELECT count(*) FROM products WHERE NOT active AND revision=2"
        ).scalar_one()
        == 3
    )


@pytest.mark.parametrize("extension", [True, False])
def test_search(catalog_db: Connection, extension: bool) -> None:
    c = catalog_db
    labels = {**LABELS, ("fndds", "1"): ("Молоко", ["Молоко цельное"])}
    load_catalog(c, CATALOG, labels, expected=3)
    if extension:
        c.exec_driver_sql("SET LOCAL search_path TO pg_temp,public")
        assert c.exec_driver_sql("SELECT word_similarity('йогрт','йогурт')").scalar_one() >= 0.45
    assert [r["name_ru"] for r in find_products(c, " ЙОГРТ ")] == ["Йогурт"]
    assert [r["name_ru"] for r in find_products(c, "малако")] == ["Молоко"]
    assert find_products(c, "холоко")[0]["name_ru"] == "Молоко"
    assert len(find_products(c, "молоко")) == 1
    assert find_products(c, "ex", 1)[0]["brand"] == "Example"
    assert find_products(c, "%_") == []
    assert find_products(c, "zzzxxxzzz") == []
    c.exec_driver_sql("UPDATE products SET active=false WHERE source='sr'")
    assert find_products(c, "йогурт") == []


def test_reload_update_and_search(catalog_db: Connection) -> None:
    c = catalog_db
    assert load_catalog(c, CATALOG, LABELS, expected=3) == (3, 0)
    assert load_catalog(c, CATALOG, LABELS, expected=3) == (0, 0)
    assert search(c, "ЙОГУРТ") == [("sr", "1")]
    assert search(c, "натуральный") == [("sr", "1")]
    assert search(c, "example bar") == [("branded", "1")]
    assert search(c, "%_") == []
    changed = replace(BASE, kcal=Decimal(120), name="Plain cultured milk")
    assert load_catalog(c, [changed, DISH, BAR], {}, expected=3) == (1, 0)
    assert search(c, "yogurt") == []
    assert search(c, "йогурт") == [("sr", "1")]
    assert search(c, "cultured") == [("sr", "1")]
    assert c.exec_driver_sql("SELECT revision FROM products WHERE source='sr'").scalar_one() == 2
    new = replace(BAR, key="2", record="45", brand="Other")
    assert load_catalog(c, [changed, DISH, new], {}, expected=3) == (1, 1)
    assert search(c, "example") == []
    assert search(c, "bar") == [("branded", "2")]


def test_reject_incomplete_or_duplicate_load(catalog_db: Connection) -> None:
    c = catalog_db
    load_catalog(c, CATALOG, LABELS, expected=3)
    for rows in [CATALOG[:2], [BASE, BASE, BAR], [BASE, DISH, replace(BAR, fat=Decimal(-1))]]:
        with pytest.raises(ValueError), c.begin_nested():
            load_catalog(c, rows, LABELS, expected=3)
        assert c.exec_driver_sql("SELECT count(*) FROM products WHERE active").scalar_one() == 3
        assert search(c, "example") == [("branded", "1")]
