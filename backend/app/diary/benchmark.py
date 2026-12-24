"""Сравнить чтение снимков КБЖУ без кэша, с пустым и прогретым LRU."""

import argparse
import gc
import json
import tracemalloc
from decimal import Decimal
from itertools import permutations
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter_ns

from sqlalchemy import Connection, event

from app.catalog.benchmark import p95
from app.database import create_db_engine
from app.diary.products import NutrientCache, snapshot

CAPACITY = 1024
WORKING_SET = 64
WEIGHTS = (Decimal("150"), Decimal("75"), Decimal("125.5"), Decimal("0.001"))
MODES = ("uncached", "cold", "warm")
type Keys = list[tuple[int, int]]


def retained_bytes(conn: Connection, keys: Keys) -> int:
    """Оценить объём Python-объектов, освобождённых при удалении полного LRU."""
    tracemalloc.start()
    try:
        cache = NutrientCache(CAPACITY)
        for key, revision in keys:
            snapshot(conn, key, revision, cache)
        gc.collect()
        full = tracemalloc.get_traced_memory()[0]
        del cache
        gc.collect()
        return full - tracemalloc.get_traced_memory()[0]
    finally:
        tracemalloc.stop()


def measure(conn: Connection) -> dict[str, object]:
    """Сравнить одинаковые порции. Прогрев и замер памяти не входят в тайминги."""
    active = conn.exec_driver_sql("SELECT count(*) FROM products WHERE active").scalar_one()
    keys: Keys = [
        (row.id, row.revision)
        for row in conn.exec_driver_sql(
            "SELECT id, revision FROM products WHERE active ORDER BY source, source_key LIMIT %s",
            (CAPACITY,),
        )
    ]
    if len(keys) < CAPACITY:
        raise ValueError(f"Для замера нужно минимум {CAPACITY} активных продуктов")
    products = keys[:WORKING_SET]
    cases = [(key, rev, grams) for grams in WEIGHTS for key, rev in products]
    rng = Random(42)
    elapsed: dict[str, list[float]] = {mode: [] for mode in MODES}
    counts = dict.fromkeys(MODES, 0)
    queries = 0

    def count_query(*args: object) -> None:
        nonlocal queries
        queries += 1

    # Получаем эталон и прогреваем оба пути чтения до включения таймера.
    expected = {case: snapshot(conn, case[0], case[1], None)[1].portion(case[2]) for case in cases}
    warm = NutrientCache(CAPACITY)
    for key, rev in products:
        snapshot(conn, key, rev, warm)

    event.listen(conn, "before_cursor_execute", count_query)
    try:
        # Каждый режим дважды идёт первым, вторым и последним.
        for order in permutations(MODES):
            rng.shuffle(cases)
            for mode in order:
                cache = None
                if mode == "warm":
                    cache = warm
                elif mode == "cold":
                    cache = NutrientCache(CAPACITY)
                queries = 0
                for case in cases:
                    key, rev, grams = case
                    start = perf_counter_ns()
                    portion = snapshot(conn, key, rev, cache)[1].portion(grams)
                    elapsed[mode].append((perf_counter_ns() - start) / 1_000_000)
                    if portion != expected[case]:
                        raise RuntimeError(f"Расхождение КБЖУ для продукта {key} в режиме {mode}")
                counts[mode] += queries
    finally:
        event.remove(conn, "before_cursor_execute", count_query)

    return {
        "postgres": conn.exec_driver_sql("SHOW server_version").scalar_one(),
        "active": active,
        "capacity": CAPACITY,
        "full_cache_retained_bytes": retained_bytes(conn, keys),
        "products_per_round": WORKING_SET,
        "grams": [str(weight) for weight in WEIGHTS],
        "rounds": len(elapsed["uncached"]) // len(cases),
        "equal_portions": True,
        "results": {
            mode: {
                "samples": len(times),
                "sql_statements": counts[mode],
                "total_ms": round(sum(times), 3),
                "median_ms": round(median(times), 3),
                "p95_ms": round(p95(times), 3),
            }
            for mode, times in elapsed.items()
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    engine = create_db_engine()
    try:
        with engine.connect() as conn:
            # FOR SHARE требует обычной транзакции. При выходе блокировки снимаются.
            conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            report = measure(conn)
    finally:
        engine.dispose()
    result = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(result + "\n", encoding="utf-8")
    print(result)


if __name__ == "__main__":
    main()
