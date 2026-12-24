import csv
import io
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

import pytest

from app.catalog.benchmark import p95
from app.catalog.importer import read_products, search_terms, translations
from app.catalog.model import DATA, KINDS, SIZE, Product, normalize
from app.catalog.prepare import branded, products

SAMPLE = Product(
    "sr", "42", "12", "v1", "Yogurt", "", Decimal(100), Decimal(4), Decimal(4), Decimal(12)
)


def test_normalization_and_names() -> None:
    assert normalize("  СВЁКЛА,\t  свежая! ") == "свекла свежая"
    assert normalize("Ａ_B / 100%") == "a b 100"
    assert normalize("%_") == ""
    item = replace(SAMPLE, brand="Пример")
    assert search_terms(item, "Йогурт", ["ЙОГУРТ", ""]) == [
        "yogurt",
        "йогурт",
        "пример",
        "пример yogurt",
    ]
    assert item.identity() != replace(item, brand="Другой").identity()


@pytest.mark.parametrize("value", ["-1", "NaN", "Infinity", "900.01"])
def test_invalid_energy(value: str) -> None:
    assert not replace(SAMPLE, kcal=Decimal(value)).valid()


def test_macro_limits() -> None:
    assert replace(SAMPLE, carbs=Decimal(93)).valid()
    assert not replace(SAMPLE, carbs=Decimal("93.1")).valid()
    assert not replace(SAMPLE, protein=Decimal("-1")).valid()
    assert not replace(SAMPLE, source="branded").valid()


def test_fndds_codes_and_incomplete_rows(tmp_path: Path) -> None:
    with ZipFile(tmp_path / "data.zip", "w") as archive:
        archive.writestr("a/survey_fndds_food.csv", "fdc_id,food_code\n1,001\n2,002")
        archive.writestr("a/food.csv", 'id,type,name,cat\n1,x,"Soup, tomato",3804\n2,x,Stew,3002')
        archive.writestr(
            "a/food_nutrient.csv",
            "id,fdc_id,nutrient_id,amount\n1,1,208,42\n2,1,203,2\n3,1,204,0\n"
            "4,1,205,8\n5,2,208,20\n6,2,203,2\n7,2,204,1\n8,2,205,",
        )
        items = list(products(archive, "fndds", "v1"))
    assert len(items) == 1
    assert items[0].name == "Soup, tomato"
    assert items[0].key == "001"
    assert items[0].fat == 0


@pytest.mark.parametrize(
    "unit,discontinued,kept", [("g", "", True), ("ml", "", False), ("g", "2024-01-02", False)]
)
def test_latest_brand_version(tmp_path: Path, unit: str, discontinued: str, kept: bool) -> None:
    key = "00009800800278"
    with ZipFile(tmp_path / "test.zip", "w") as archive:
        with archive.open("d/branded_food.csv", "w") as binary:
            with io.TextIOWrapper(binary, encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(range(17))
                for i, code, u, end in [(1, key[2:], "g", ""), (2, key, unit, discontinued)]:
                    writer.writerow([i, "", "Example", "", code, "", "", "", u, *[""] * 7, end])
        archive.writestr(
            "d/food.csv", "id,t,name,cat,date\n1,x,Old,x,2024-01-01\n2,x,New,x,2024-01-01"
        )
        assert branded(archive) == ({"2": (key, "New", "Example")} if kept else {})


def test_release_integrity() -> None:
    keys = set()
    identities = set()
    records = set()
    for product in read_products(DATA / "products.csv.gz"):
        assert product.valid()
        keys.add((product.source, product.key))
        identities.add(product.identity())
        records.add(product.record)
    assert len(keys) == len(identities) == len(records) == SIZE
    assert {s for s, _ in keys} == set(KINDS)
    assert translations(DATA / "ru.csv").keys() <= keys
    with (DATA / "queries.csv").open(encoding="utf-8") as file:
        cases = list(csv.DictReader(file, delimiter=";"))
    assert all((c["source"], c["key"]) in keys for c in cases)
    assert len({c[k] for c in cases for k in ("query", "typo")}) == 2 * len(cases)


def test_nearest_rank() -> None:
    assert p95(list(range(20, 0, -1))) == 19
    assert p95([5]) == 5
