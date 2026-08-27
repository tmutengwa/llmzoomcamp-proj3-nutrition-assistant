"""Keyword retrieval over products via DuckDB's FTS extension (BM25)."""

from __future__ import annotations

import duckdb

FTS_INDEXED_COLUMNS = ["product_name", "brands", "categories", "ingredients_text"]


def ensure_fts_index(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("INSTALL fts")
    con.execute("LOAD fts")
    con.execute(
        f"""
        PRAGMA create_fts_index(
            'products', 'code', {", ".join(f"'{c}'" for c in FTS_INDEXED_COLUMNS)},
            overwrite=1
        )
        """
    )


def text_search(con: duckdb.DuckDBPyConnection, query: str, limit: int = 10) -> list[dict]:
    """BM25 keyword search. Returns [{code, product_name, category, score}], best first."""
    con.execute("LOAD fts")
    rows = con.execute(
        """
        SELECT p.code, p.product_name, p.category, fts.score
        FROM (
            SELECT *, fts_main_products.match_bm25(code, ?) AS score
            FROM products
        ) fts
        JOIN products p ON p.code = fts.code
        WHERE fts.score IS NOT NULL
        ORDER BY fts.score DESC
        LIMIT ?
        """,
        [query, limit],
    ).fetchall()
    return [
        {"code": r[0], "product_name": r[1], "category": r[2], "score": r[3]}
        for r in rows
    ]
