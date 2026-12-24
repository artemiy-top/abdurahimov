"""Воспроизводимый замер базового поиска без исправления опечаток."""

import argparse
import csv
import json
import math
import random
from collections.abc import Callable, Sequence
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from sqlalchemy import Connection, text

from app.catalog.model import DATA, SIZE, normalize
from app.database import create_db_engine

BASELINE = text("""
    SELECT p.source, p.source_key
    FROM product_terms t JOIN products p ON p.id=t.product_id
    WHERE p.active AND t.term LIKE :substring
    GROUP BY p.id
    ORDER BY min(CASE WHEN t.term=:term THEN 0
                      WHEN t.term LIKE :prefix THEN 1 ELSE 2 END), p.id
    LIMIT 10
""")


def search(conn: Connection, query: str) -> list[tuple[str, str]]:
    """Найти до десяти ключей. Приоритет у точного совпадения, затем префикса."""
    term = normalize(query)
    if not term:
        return []
    params = {"term": term, "prefix": term + "%", "substring": "%" + term + "%"}
    return [(r.source, r.source_key) for r in conn.execute(BASELINE, params)]


def p95(values: Sequence[float]) -> float:
    """Эмпирический перцентиль по ближайшему рангу."""
    return sorted(values)[math.ceil(len(values) * 0.95) - 1]


def measure(
    conn: Connection,
    rounds: int,
    lookup: Callable[[Connection, str], list[tuple[str, str]]] = search,
    method: str = "substring-v1",
) -> dict[str, object]:
    count = conn.exec_driver_sql("SELECT count(*) FROM products WHERE active").scalar_one()
    if count != SIZE or rounds < 1:
        raise ValueError(f"Нужно {SIZE} активных позиций и хотя бы один раунд")
    with (DATA / "queries.csv").open(encoding="utf-8") as file:
        cases = [
            (r["source"], r["key"], kind, r[kind])
            for r in csv.DictReader(file, delimiter=";")
            for kind in ("query", "typo")
        ]
    ranks: dict[str, int | None] = {}
    elapsed: dict[str, list[float]] = {q: [] for _, _, _, q in cases}
    rng = random.Random(42)
    for i in range(rounds + 1):
        order = cases.copy()
        rng.shuffle(order)
        for source, key, _, query in order:
            start = perf_counter_ns()
            results = lookup(conn, query)
            duration = (perf_counter_ns() - start) / 1_000_000
            rank = results.index((source, key)) + 1 if (source, key) in results else None
            if i == 0:
                ranks[query] = rank
            else:
                if rank != ranks[query]:
                    raise RuntimeError(f"Нестабильная выдача: {query}")
                elapsed[query].append(duration)
    times = [ms for series in elapsed.values() for ms in series]
    return {
        "method": method,
        "active": count,
        "postgres": conn.exec_driver_sql("SHOW server_version").scalar_one(),
        "files": {
            f: sha256((DATA / f).read_bytes()).hexdigest()
            for f in ("products.csv.gz", "ru.csv", "queries.csv")
        },
        "warmup": len(cases),
        "rounds": rounds,
        "samples": len(times),
        "median_ms": round(median(times), 3),
        "p95_ms": round(p95(times), 3),
        "hits_at_10": {
            kind: sum(ranks[q] is not None for _, _, k, q in cases if k == kind)
            for kind in ("query", "typo")
        },
        "results": [
            {
                "source": source,
                "key": key,
                "type": kind,
                "query": q,
                "rank": ranks[q],
                "ms": [round(v, 3) for v in elapsed[q]],
            }
            for source, key, kind, q in cases
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    engine = create_db_engine()
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            report = measure(conn, args.rounds)
        if args.output:
            args.output.write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        print({k: v for k, v in report.items() if k not in ("results", "files")})
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
