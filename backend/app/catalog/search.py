"""Поиск по нормализованным именам, брендам и синонимам."""

from difflib import SequenceMatcher

from sqlalchemy import Connection, RowMapping, text

from app.catalog.model import normalize

# Приоритет у точного совпадения и начала термина. Для остальных учитываем
# наиболее похожую часть названия, чтобы не штрафовать длинные описания.
FUZZY = text("""
    SELECT p.*, max(CASE
        WHEN t.term = :term THEN 4
        WHEN t.term LIKE :prefix THEN 3
        WHEN t.term LIKE :substring THEN 2
        ELSE word_similarity(:term, t.term)
    END) AS score
    FROM product_terms t JOIN products p ON p.id=t.product_id
    WHERE p.active AND t.term %> :term
    GROUP BY p.id ORDER BY score DESC, p.id
    LIMIT :limit
""")

LITERAL = text("""
    SELECT p.*, min(CASE WHEN t.term=:term THEN 0
                         WHEN t.term LIKE :prefix THEN 1 ELSE 2 END) AS priority
    FROM product_terms t JOIN products p ON p.id=t.product_id
    WHERE p.active AND t.term LIKE :pattern
    GROUP BY p.id ORDER BY priority, p.id
    LIMIT :limit
""")

NEARBY = text("""
    SELECT t.product_id, t.term
    FROM product_terms t JOIN products p ON p.id=t.product_id
    WHERE p.active AND (t.term LIKE :start OR t.term LIKE :ending)
      AND length(t.term) BETWEEN :low AND :high
    ORDER BY abs(length(t.term) - :size), t.product_id, t.term
    LIMIT 256
""")


def similar_short_names(conn: Connection, term: str, limit: int) -> list[RowMapping]:
    """Резерв для слов с малым числом общих триграмм, например «малако»."""
    size = len(term)
    if not 4 <= size <= 32:
        return []
    matches: dict[int, float] = {}
    params = {
        "start": term[0] + "%",
        "ending": "%" + term[-3:],
        "size": size,
        "low": size - 2,
        "high": size + 2,
    }
    for product_id, name in conn.execute(NEARBY, params):
        ratio = SequenceMatcher(None, term, name).ratio()
        if ratio >= max(2 / 3, (size - 2) / size):
            matches[product_id] = max(ratio, matches.get(product_id, 0.0))
    if not matches:
        return []
    ids = sorted(matches, key=lambda i: (-matches[i], i))[:limit]
    return list(
        conn.execute(
            text("""
        SELECT * FROM products WHERE active AND id=ANY(:ids)
        ORDER BY array_position(CAST(:ids AS bigint[]), id)
    """),
            {"ids": ids},
        ).mappings()
    )


def find_products(conn: Connection, query: str, limit: int = 10) -> list[RowMapping]:
    """Вернуть уникальные активные карточки в порядке релевантности."""
    term = normalize(query)
    if not term:
        return []
    params = {
        "term": term,
        "prefix": term + "%",
        "substring": "%" + term + "%",
        "pattern": term + "%" if len(term) < 3 else "%" + term + "%",
        "limit": limit,
    }
    fuzzy = (
        len(term) >= 3
        and conn.exec_driver_sql("""
        SELECT to_regprocedure('word_similarity(text,text)') IS NOT NULL,
               set_config('pg_trgm.word_similarity_threshold','0.45',true)
    """).scalar_one()
    )
    rows = list(conn.execute(FUZZY if fuzzy else LITERAL, params).mappings())
    return rows or similar_short_names(conn, term, limit)
