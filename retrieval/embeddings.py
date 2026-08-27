"""Product embeddings: build searchable text per product, embed via OpenAI,
store alongside the product rows in DuckDB.

Embeddings live in their own table (product_embeddings) rather than as a
column on `products` so ingestion (off_ingest) stays fully independent of
which embedding model/provider retrieval happens to use.
"""

from __future__ import annotations

import os
from pathlib import Path

import duckdb

EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIM = 1536
EMBED_BATCH_SIZE = 100

EMBEDDINGS_SCHEMA = """
CREATE TABLE IF NOT EXISTS product_embeddings (
    code VARCHAR PRIMARY KEY,
    model VARCHAR,
    embedding DOUBLE[]
)
"""


def build_document(product: dict) -> str:
    """Flatten a product row into the text we embed and full-text-index.

    Same text is used for FTS and for vector embedding so both retrieval
    paths are searching the same content.
    """
    parts = [
        product.get("product_name") or "",
        product.get("brands") or "",
        product.get("category") or "",
        product.get("categories") or "",
        product.get("ingredients_text") or "",
    ]
    return " | ".join(p for p in parts if p)


def _client():
    from openai import OpenAI

    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError(
            "OPENAI_API_KEY is not set. Export it (or put it in .env) before "
            "running embedding/agent code."
        )
    return OpenAI(api_key=api_key)


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed a batch of texts via OpenAI. Caller handles chunking."""
    client = _client()
    resp = client.embeddings.create(model=EMBEDDING_MODEL, input=texts)
    return [row.embedding for row in resp.data]


def ensure_embeddings_table(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(EMBEDDINGS_SCHEMA)


def embed_products(db_path: Path | str = "data/off_products.duckdb") -> int:
    """Embed any product not yet present in product_embeddings for the
    current EMBEDDING_MODEL. Returns the number of products embedded.
    """
    con = duckdb.connect(str(db_path))
    ensure_embeddings_table(con)

    rows = con.execute(
        """
        SELECT p.code, p.product_name, p.brands, p.category, p.categories, p.ingredients_text
        FROM products p
        LEFT JOIN product_embeddings e ON e.code = p.code AND e.model = ?
        WHERE e.code IS NULL
        """,
        [EMBEDDING_MODEL],
    ).fetchall()
    columns = ["code", "product_name", "brands", "category", "categories", "ingredients_text"]
    pending = [dict(zip(columns, row)) for row in rows]

    embedded = 0
    for i in range(0, len(pending), EMBED_BATCH_SIZE):
        batch = pending[i : i + EMBED_BATCH_SIZE]
        docs = [build_document(p) for p in batch]
        vectors = embed_texts(docs)
        con.executemany(
            "INSERT INTO product_embeddings (code, model, embedding) VALUES (?, ?, ?)",
            [[p["code"], EMBEDDING_MODEL, vec] for p, vec in zip(batch, vectors)],
        )
        embedded += len(batch)
        print(f"  embedded {embedded}/{len(pending)}")

    con.close()
    return embedded


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db-path", default="data/off_products.duckdb")
    args = parser.parse_args()
    n = embed_products(args.db_path)
    print(f"Embedded {n} new products with {EMBEDDING_MODEL}.")
