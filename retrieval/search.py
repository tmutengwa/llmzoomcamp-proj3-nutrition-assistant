"""Hybrid retrieval: merge keyword (FTS/BM25) and vector search results via
Reciprocal Rank Fusion, so callers don't have to reconcile two different
score scales.
"""

from __future__ import annotations

import duckdb

from retrieval.text_search import text_search
from retrieval.vector_search import vector_search

RRF_K = 60  # standard smoothing constant for reciprocal rank fusion


def hybrid_search(
    con: duckdb.DuckDBPyConnection,
    query: str,
    limit: int = 10,
    candidate_pool: int = 25,
) -> list[dict]:
    """Rank products by combining BM25 and vector search rankings (RRF).
    Returns [{code, product_name, category, score}], best first.
    """
    text_hits = text_search(con, query, limit=candidate_pool)
    vector_hits = vector_search(con, query, limit=candidate_pool)

    fused: dict[str, float] = {}
    meta: dict[str, dict] = {}
    for hits in (text_hits, vector_hits):
        for rank, hit in enumerate(hits):
            fused[hit["code"]] = fused.get(hit["code"], 0.0) + 1.0 / (RRF_K + rank + 1)
            meta[hit["code"]] = hit

    ranked = sorted(fused.items(), key=lambda kv: kv[1], reverse=True)[:limit]
    return [
        {
            "code": code,
            "product_name": meta[code]["product_name"],
            "category": meta[code]["category"],
            "score": score,
        }
        for code, score in ranked
    ]
