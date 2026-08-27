"""Semantic retrieval over products via OpenAI embeddings + DuckDB cosine
similarity (list_cosine_similarity — no vector extension needed)."""

from __future__ import annotations

import duckdb

from retrieval.embeddings import EMBEDDING_MODEL, embed_texts


def vector_search(con: duckdb.DuckDBPyConnection, query: str, limit: int = 10) -> list[dict]:
    """Embed `query` and rank products by cosine similarity. Returns
    [{code, product_name, category, score}], best first.
    """
    [query_vector] = embed_texts([query])
    rows = con.execute(
        """
        SELECT p.code, p.product_name, p.category,
               list_cosine_similarity(e.embedding, ?) AS score
        FROM product_embeddings e
        JOIN products p ON p.code = e.code
        WHERE e.model = ?
        ORDER BY score DESC
        LIMIT ?
        """,
        [query_vector, EMBEDDING_MODEL, limit],
    ).fetchall()
    return [
        {"code": r[0], "product_name": r[1], "category": r[2], "score": r[3]}
        for r in rows
    ]
