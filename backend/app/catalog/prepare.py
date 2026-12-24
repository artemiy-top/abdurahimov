"""Собрать воспроизводимый срез FoodData Central из ZIP без распаковки на диск."""

import argparse
import csv
import gzip
import hashlib
import io
import zlib
from collections.abc import Iterator
from dataclasses import astuple, fields
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

from app.catalog.model import DATA, SIZE, Product

RELEASES = {
    "sr": (
        "sr_legacy_food_csv_2018-04",
        "b80817294b8850530aaedf2e515c02593b1824f763a0ff356e5c2081643e6fd0",
    ),
    "fndds": (
        "survey_food_csv_2024-10-31",
        "5ccc25ec2777a8982fbb61378a42f415316173eb11e48c9a8ba4cb19f5a4f29c",
    ),
    "branded": (
        "branded_food_csv_2026-10-29",
        "17f1e52ea91854d8c6c266487597bf1dd6ce63441bfe27c9e61f64e2768440c7",
    ),
}


def rows(archive: ZipFile, table: str) -> Iterator[list[str]]:
    """Проверить структуру таблицы и читать CSV построчно, включая поля с переносами."""
    name = next(p for p in archive.namelist() if p.endswith(f"/{table}.csv"))
    with (
        archive.open(name) as stream,
        io.TextIOWrapper(stream, encoding="utf-8-sig", newline="") as text,
    ):
        reader = csv.reader(text)
        header = next(reader)
        for row in reader:
            if not row:
                continue
            if len(row) != len(header):
                raise ValueError(f"{name}, строка {reader.line_num}: неверное число полей")
            yield row


def branded(archive: ZipFile) -> dict[str, tuple[str, str, str]]:
    """Выбрать последнюю версию GTIN до фильтрации, включая снятые с продажи."""
    # Одинаковая корзина у всех версий GTIN. Достаточно трети кодов с запасом.
    candidates: dict[str, tuple[str, str]] = {}
    for row in rows(archive, "branded_food"):
        raw = row[4].strip()
        if not raw.isdecimal() or len(raw) not in (8, 12, 13, 14):
            continue
        # Один товар может встречаться как UPC и как GTIN-14 с ведущими нулями.
        key = raw.zfill(14)
        if zlib.crc32(key.encode()) % 3:
            continue
        brand = row[2].strip() if row[8].lower() == "g" and not row[16].strip() else ""
        candidates[row[0]] = key, brand
    latest: dict[str, tuple[str, int, str, str]] = {}
    for row in rows(archive, "food"):
        if row[0] not in candidates:
            continue
        key, brand = candidates[row[0]]
        item = row[4], int(row[0]), row[2].strip(), brand
        if key not in latest or item[:2] > latest[key][:2]:
            latest[key] = item
    return {
        str(record): (key, name, brand) for key, (_, record, name, brand) in latest.items() if brand
    }


def descriptions(archive: ZipFile, source: str) -> dict[str, tuple[str, str, str]]:
    if source == "branded":
        return branded(archive)
    table = "survey_fndds_food" if source == "fndds" else "sr_legacy_food"
    keys = {row[0]: row[1] for row in rows(archive, table)}
    result = {}
    for row in rows(archive, "food"):
        if source == "sr":
            if row[3] not in {
                "1",
                "2",
                "5",
                "9",
                "10",
                "11",
                "12",
                "13",
                "15",
                "16",
                "17",
                "18",
                "20",
            }:
                continue
        elif not ("3000" <= row[3] < "3900"):
            continue
        if row[0] in keys:
            result[row[0]] = keys[row[0]], row[2].strip(), ""
    return result


def products(archive: ZipFile, source: str, release: str) -> Iterator[Product]:
    foods = descriptions(archive, source)
    # В FNDDS колонка nutrient_id содержит номера нутриентов, а не идентификаторы FDC.
    ids = ("208", "203", "204", "205") if source == "fndds" else ("1008", "1003", "1004", "1005")
    nutrients: dict[str, dict[str, str]] = {}
    for row in rows(archive, "food_nutrient"):
        if row[2] in ids and row[1] in foods and row[3].strip():
            nutrients.setdefault(row[1], {})[row[2]] = row[3]
    for record, (key, name, brand) in sorted(
        foods.items(), key=lambda item: (zlib.crc32(item[1][0].encode()), item[1][0])
    ):
        values = nutrients.get(record, {})
        if len(values) != 4:
            continue
        kcal, protein, fat, carbs = (Decimal(values[i]) for i in ids)
        product = Product(source, key, record, release, name, brand, kcal, protein, fat, carbs)
        if product.valid() and kcal > 0 and protein + fat + carbs > 0:
            yield product


def prepare(directory: Path, destination: Path) -> None:
    seen: set[tuple[str, str]] = set()
    selected: list[Product] = []
    for source, (tag, digest) in RELEASES.items():
        path = directory / f"FoodData_Central_{tag}.zip"
        with path.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != digest:
                raise ValueError(f"Контрольная сумма не совпала: {path.name}")
        count = 0
        with ZipFile(path) as archive:
            for product in products(archive, source, tag.split("_")[-1]):
                identity = product.identity()
                if identity in seen:
                    continue
                seen.add(identity)
                selected.append(product)
                count += 1
                if len(selected) == SIZE:
                    break
        print(source, count, flush=True)
        if not count:
            raise ValueError(f"Нет данных в {source}")
    if len(selected) != SIZE:
        raise ValueError(f"Собрано только {len(selected)} позиций")
    destination.parent.mkdir(exist_ok=True, parents=True)
    with gzip.GzipFile(filename=str(destination), mode="wb", mtime=0) as binary:
        with io.TextIOWrapper(binary, encoding="utf-8", newline="") as output:
            writer = csv.writer(output)
            writer.writerow([field.name for field in fields(Product)])
            writer.writerows(map(astuple, selected))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    prepare(args.directory, DATA / "products.csv.gz")
