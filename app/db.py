"""Shared DuckDB connection helper for the API layer."""

from __future__ import annotations

import os

import duckdb

DB_PATH = os.environ.get("DB_PATH", "data/off_products.duckdb")


def get_connection() -> duckdb.DuckDBPyConnection:
    """Open a fresh connection per call.

    DuckDB is single-writer; a demo-scale service (Render single instance,
    or low-concurrency Lambda) is fine sharing the file this way. A
    higher-concurrency deployment would need a client/server DB instead.
    """
    return duckdb.connect(DB_PATH)
