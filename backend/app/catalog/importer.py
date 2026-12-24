"""Загрузить проверенный срез в PostgreSQL. Запускать после миграций."""

import argparse
import csv
import gzip
from collections.abc import Iterable, Iterator
from dataclasses import fields
from decimal import Decimal
from pathlib import Path

import psycopg
from sqlalchemy import Connection

from app.catalog.model import DATA, KINDS, SIZE, Product, normalize
from app.database import create_db_engine

type Key = tuple[str, str]
type Translations = dict[Key, tuple[str, list[str]]]


def read_products(path: Path) -> Iterator[Product]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream)
        if next(reader, None) != [field.name for field in fields(Product)]:
            raise ValueError("Неверный формат каталога")
        for source, key, record, release, name, brand, kcal, protein, fat, carbs in reader:
            yield Product(
                source,
                key,
                record,
                release,
                name,
                brand,
                Decimal(kcal),
                Decimal(protein),
                Decimal(fat),
                Decimal(carbs),
            )


def translations(path: Path) -> Translations:
    result: Translations = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, delimiter=";"):
            key = row["source"], row["key"]
            if key in result or not normalize(row["name_ru"]):
                raise ValueError(f"Ошибка перевода: {key}")
            result[key] = row["name_ru"], row["aliases"].split("|")
    return result


def search_terms(product: Product, name_ru: str, aliases: list[str]) -> list[str]:
    """Индексировать целые выражения, не добавляя пустые и повторные термины."""
    names = [product.name, name_ru, product.brand, *aliases]
    if product.brand:
        names.append(f"{product.brand} {product.name}")
    return sorted({normalize(name) for name in names} - {""})


def load_catalog(
    conn: Connection,
    products: Iterable[Product],
    labels: Translations,
    *,
    expected: int = SIZE,
    if_empty: bool = False,
) -> tuple[int, int]:
    """В транзакции вызывающего кода вернуть число изменённых и отключённых карточек."""
    sql = conn.exec_driver_sql
    sql("SELECT pg_advisory_xact_lock(73510483)")
    # Проверяем после блокировки, чтобы второй контейнер увидел результат первого.
    if if_empty and sql("SELECT EXISTS(SELECT FROM products)").scalar_one():
        return 0, 0
    sql("""
        CREATE TEMP TABLE incoming (
            source text, source_key text, source_record text, release_tag text,
            kind text, original_name text, name_ru text, brand text,
            kcal numeric, protein numeric, fat numeric, carbs numeric, terms text[],
            PRIMARY KEY (source, source_key), UNIQUE (source, source_record)
        ) ON COMMIT DROP
    """)
    previous = {
        (row.source, row.source_key): row.name_ru
        for row in sql("SELECT source,source_key,name_ru FROM products WHERE name_ru IS NOT NULL")
    }
    raw = conn.connection.driver_connection
    if not isinstance(raw, psycopg.Connection):
        raise TypeError("Для COPY требуется Psycopg 3")
    seen: set[tuple[str, str]] = set()
    sources: set[str] = set()
    unused = set(labels)
    with raw.cursor() as cursor, cursor.copy("COPY incoming FROM STDIN") as copy:
        for p in products:
            key = p.source, p.key
            identity = p.identity()
            if not p.valid() or identity in seen:
                raise ValueError(f"Неверная или повторная позиция: {key}")
            seen.add(identity)
            sources.add(p.source)
            unused.discard(key)
            name_ru, aliases = labels.get(key, (previous.get(key, ""), []))
            copy.write_row(
                (
                    p.source,
                    p.key,
                    p.record,
                    p.release,
                    KINDS[p.source],
                    p.name,
                    name_ru or None,
                    p.brand or None,
                    p.kcal,
                    p.protein,
                    p.fat,
                    p.carbs,
                    search_terms(p, name_ru, aliases),
                )
            )
    if len(seen) != expected or sources != set(KINDS) or unused:
        raise ValueError(f"Неполный срез: {len(seen)} строк, {len(unused)} лишних переводов")
    sql("ANALYZE incoming")
    changed = sql("""
        UPDATE products p SET
            (source_record, release_tag, kind, original_name, name_ru, brand,
             kcal, protein, fat, carbs, active, revision) =
            (i.source_record,i.release_tag,i.kind,i.original_name,i.name_ru,i.brand,
             i.kcal,i.protein,i.fat,i.carbs,true,p.revision+1)
        FROM incoming i
        WHERE (p.source,p.source_key)=(i.source,i.source_key)
          AND (p.source_record,p.release_tag,p.kind,p.original_name,p.name_ru,p.brand,
               p.kcal,p.protein,p.fat,p.carbs,p.active)
            IS DISTINCT FROM
              (i.source_record,i.release_tag,i.kind,i.original_name,i.name_ru,i.brand,
               i.kcal,i.protein,i.fat,i.carbs,true)
    """).rowcount
    changed += sql("""
        INSERT INTO products (source,source_key,source_record,release_tag,kind,original_name,
                              name_ru,brand,kcal,protein,fat,carbs)
        SELECT source,source_key,source_record,release_tag,kind,original_name,
               name_ru,brand,kcal,protein,fat,carbs
        FROM incoming i WHERE NOT EXISTS (
            SELECT FROM products p WHERE (p.source,p.source_key)=(i.source,i.source_key)
        ) ORDER BY source,source_key
    """).rowcount
    disabled = sql("""
        UPDATE products p SET active=false,revision=revision+1
        WHERE active AND source IN (SELECT DISTINCT source FROM incoming)
          AND NOT EXISTS (
            SELECT FROM incoming i WHERE (i.source,i.source_key)=(p.source,p.source_key)
          )
    """).rowcount
    sql("""
        DELETE FROM product_terms t USING products p, incoming i
        WHERE t.product_id=p.id AND (p.source,p.source_key)=(i.source,i.source_key)
          AND NOT (t.term=ANY(i.terms))
    """)
    sql("""
        INSERT INTO product_terms (product_id,term)
        SELECT p.id,unnest(i.terms)
        FROM incoming i JOIN products p USING (source,source_key)
        ON CONFLICT DO NOTHING
    """)
    sql("DROP TABLE pg_temp.incoming")
    return changed, disabled


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--if-empty", action="store_true", help="Загрузить только при пустой таблице products"
    )
    args = parser.parse_args()
    engine = create_db_engine()
    try:
        with engine.begin() as conn:
            changed, disabled = load_catalog(
                conn,
                read_products(DATA / "products.csv.gz"),
                translations(DATA / "ru.csv"),
                if_empty=args.if_empty,
            )
            if args.if_empty and not changed:
                print("Каталог уже заполнен. Импорт пропущен.")
                return
            conn.exec_driver_sql("ANALYZE products, product_terms")
        print(f"Всего: {SIZE}, добавлено или обновлено: {changed}, отключено: {disabled}")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
