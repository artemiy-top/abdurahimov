"""Проверка локального образа через HTTP в собственной гостевой сессии."""

import argparse
import csv
import json
from decimal import Decimal
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter_ns

import httpx

from app.catalog.benchmark import p95
from app.catalog.model import DATA

REPORT = "/api/v1/reports?from=2028-01-01&to=2028-12-31"
SESSION = "/api/v1/session"
PRODUCTS = "/api/v1/products"
ENTRIES = "/api/v1/entries"


def check_diary(client: httpx.Client) -> None:
    """Сверить порцию с високосным отчётом и проверить изоляцию после выхода."""
    assert client.get(REPORT).status_code == 401
    assert client.post(SESSION).raise_for_status().json()["mode"] == "guest"
    items = client.get(PRODUCTS, params={"q": "йогрт"}).raise_for_status().json()["items"]
    product = next(p for p in items if "йогурт" in (p["name_ru"] or "").lower())
    data = {
        "date": "2028-02-29",
        "meal": "breakfast",
        "grams": "150.5",
        "product_id": product["id"],
        "product_revision": product["revision"],
    }
    entry = client.post(ENTRIES, json=data).raise_for_status().json()
    path = f"{ENTRIES}/{entry['id']}"
    expected = {
        key: Decimal(value) * Decimal("1.505") for key, value in product["per_100g"].items()
    }
    assert {key: Decimal(value) for key, value in entry["portion"].items()} == expected
    result = client.get(REPORT).raise_for_status()
    assert result.headers["cache-control"] == "no-store"
    report = result.json()
    assert len(report["days"]) == 366 and report["days"][59]["date"] == data["date"]
    assert report["days"][59]["total"] == report["total"] == entry["portion"]
    update = {"version": entry["version"], "grams": "100"}
    changed = client.patch(path, json=update).raise_for_status().json()
    assert changed["portion"] == product["per_100g"]
    assert client.patch(path, json=update).status_code == 409
    client.delete(path, params={"version": changed["version"]}).raise_for_status()
    assert set(client.get(REPORT).raise_for_status().json()["total"].values()) == {"0"}
    client.delete(SESSION).raise_for_status()
    assert client.get(REPORT).status_code == 401


def measure_search(client: httpx.Client, rounds: int) -> dict[str, object]:
    with (DATA / "queries.csv").open(encoding="utf-8") as file:
        queries = [row[k] for row in csv.DictReader(file, delimiter=";") for k in ("query", "typo")]
    assert len(queries) == 48
    rng = Random(42)
    times = []
    for i in range(rounds + 1):
        rng.shuffle(queries)
        for q in queries:
            start = perf_counter_ns()
            response = client.get(PRODUCTS, params={"q": q, "limit": 10}).raise_for_status()
            elapsed = (perf_counter_ns() - start) / 1_000_000
            assert len(response.json()["items"]) <= 10
            if i:
                times.append(round(elapsed, 3))
    return {
        "warmup": len(queries),
        "samples": len(times),
        "median_ms": round(median(times), 3),
        "p95_ms": p95(times),
        "ms": times,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--output", type=Path, help="Сохранить дополнительный замер HTTP-поиска")
    args = parser.parse_args()
    base = f"http://127.0.0.1:{args.port}"
    with httpx.Client(
        base_url=base,
        headers={"Origin": base, "X-Protein-Request": "1"},
        trust_env=False,
        timeout=10,
    ) as client:
        for path in ("/", "/diary", "/reports"):
            assert 'id="app"' in client.get(path).raise_for_status().text
        assert client.get("/api/health").raise_for_status().json()["db"]["status"] == "connected"
        target = json.loads((DATA.parents[3] / "docs/openapi.json").read_text(encoding="utf-8"))
        actual = client.get("/openapi.json").raise_for_status().json()
        for path, methods in target["paths"].items():
            for method, operation in methods.items():
                assert actual["paths"][path][method]["operationId"] == operation["operationId"]
        check_diary(client)
        print("Проверены страницы, связь с БД, маршруты API, поиск, порция, отчёт и выход.")
        if args.output:
            result = measure_search(client, 5)
            args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            print({k: v for k, v in result.items() if k != "ms"})


if __name__ == "__main__":
    main()
