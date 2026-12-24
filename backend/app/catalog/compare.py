"""Сравнить планы и время поиска на независимых временных копиях терминов."""

import argparse
import json
from pathlib import Path
from time import perf_counter

from sqlalchemy import Connection, text

from app.catalog.benchmark import measure
from app.catalog.search import FUZZY, find_products
from app.database import create_db_engine

INDEXES = {
    "gin": "CREATE INDEX bench_terms ON product_terms USING gin (term gin_trgm_ops)",
    "gist": "CREATE INDEX bench_terms ON product_terms USING gist (term gist_trgm_ops(siglen=32))",
}


def lookup(conn: Connection, query: str) -> list[tuple[str, str]]:
    return [(r["source"], r["source_key"]) for r in find_products(conn, query)]


def compare(conn: Connection, method: str, rounds: int) -> dict[str, object]:
    """Не менять индексы рабочей таблицы. Временная копия живёт одну транзакцию."""
    sql = conn.exec_driver_sql
    sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
    sql("CREATE TEMP TABLE product_terms ON COMMIT DROP AS TABLE public.product_terms")
    sql("CREATE UNIQUE INDEX bench_pk ON product_terms(product_id,term)")
    sql("CREATE INDEX bench_prefix ON product_terms(term text_pattern_ops)")
    sql("ANALYZE product_terms")
    if method == "baseline":
        report = measure(conn, rounds)
        report["backend_context_bytes"] = sql(
            "SELECT sum(total_bytes)::bigint FROM pg_backend_memory_contexts"
        ).scalar_one()
        return report
    start = perf_counter()
    sql(INDEXES[method])
    build = round((perf_counter() - start) * 1000, 1)
    report = measure(conn, rounds, lookup, method)
    report["backend_context_bytes"] = sql(
        "SELECT sum(total_bytes)::bigint FROM pg_backend_memory_contexts"
    ).scalar_one()
    report["build_ms"] = build
    report["index_bytes"] = sql("SELECT pg_relation_size('bench_terms')").scalar_one()
    plans = {}
    for q in ["йогрт", "yogurt"]:
        params = {"term": q, "prefix": q + "%", "substring": "%" + q + "%", "limit": 10}
        plans[q] = list(
            conn.execute(text("EXPLAIN (ANALYZE, BUFFERS) " + FUZZY.text), params).scalars()
        )
        if method == "gist":
            plans[q + " (KNN)"] = list(
                conn.execute(
                    text("""
                EXPLAIN (ANALYZE, BUFFERS) SELECT product_id,term FROM product_terms
                ORDER BY term <->> :term LIMIT 10
            """),
                    params,
                ).scalars()
            )
    report["plans"] = plans
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    engine = create_db_engine()
    reports = []
    try:
        for method in ["baseline", *INDEXES]:
            with engine.connect() as conn:
                report = compare(conn, method, args.rounds)
                print(
                    {k: v for k, v in report.items() if k not in ("results", "files", "plans")},
                    flush=True,
                )
                reports.append(report)
    finally:
        engine.dispose()
    args.output.write_text(
        json.dumps(reports, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
