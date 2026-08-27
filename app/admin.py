"""Bounded ingestion refresh, run in-process by the web service (see the
/admin/refresh endpoint in app/main.py) rather than as a standalone script.

Render Cron Jobs can't mount the same disk as another service, so a cron
job running ingest.py directly would write to a DuckDB file the deployed
app never sees. Instead, the cron job just calls /admin/refresh over HTTP
(deploy/trigger_refresh.py) so the app — which already owns the disk —
does the fetch/load/embed itself.
"""

from __future__ import annotations

import duckdb

from app.db import DB_PATH
from off_ingest.core import DEFAULT_CATEGORIES, fetch_category, load_into_duckdb
from retrieval.embeddings import embed_products

# A periodic top-up, not a full rebuild: keeps each cron run bounded and
# fast rather than re-walking the whole category on every trigger. For a
# full/large pull, use the one-off Job path documented in render.yaml.
DEFAULT_MAX_PER_CATEGORY = 100


def refresh(max_per_category: int = DEFAULT_MAX_PER_CATEGORY) -> dict:
    all_products = []
    failed_categories = []
    for category in DEFAULT_CATEGORIES:
        # An unattended cron run shouldn't lose every category's results
        # just because OFF's API (see README's reliability note) 503s
        # through fetch_category_page's own retry budget on one of them —
        # save whatever succeeded and report the rest as failed.
        try:
            all_products.extend(fetch_category(category, max_per_category))
        except Exception as e:
            print(f"  [{category}] failed, skipping: {e}")
            failed_categories.append(category)

    load_into_duckdb(all_products, DB_PATH)
    embedded = embed_products(DB_PATH)

    con = duckdb.connect(DB_PATH, read_only=True)
    total = con.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    con.close()

    return {
        "fetched": len(all_products),
        "embedded": embedded,
        "total_products": total,
        "failed_categories": failed_categories,
    }
