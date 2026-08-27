"""Airflow DAG: automated Open Food Facts ingestion.

One mapped task per category fetches and normalizes products from the
Open Food Facts API; a single downstream task merges the results and
upserts them into the shared DuckDB knowledge base (single-writer, so the
DB write is intentionally not parallelized across categories).
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pendulum
from airflow.decorators import dag, task

from off_ingest.core import DEFAULT_CATEGORIES, fetch_category, load_into_duckdb

MAX_PRODUCTS_PER_CATEGORY = 500
DB_PATH = Path("/opt/airflow/data/off_products.duckdb")


@dag(
    dag_id="nutrition_facts_ingestion",
    description="Pull product/nutrition data from Open Food Facts into the local knowledge base",
    schedule="@daily",
    start_date=pendulum.datetime(2026, 8, 1, tz="UTC"),
    catchup=False,
    max_active_tasks=1,  # Open Food Facts' shared API rate-limits bursts of concurrent requests
    default_args={
        "retries": 3,
        "retry_delay": timedelta(minutes=1),
        "retry_exponential_backoff": True,
    },
    tags=["nutrition-assistant", "ingestion"],
)
def nutrition_facts_ingestion():
    @task
    def fetch(category: str) -> list[dict]:
        return fetch_category(category, MAX_PRODUCTS_PER_CATEGORY)

    @task
    def load(batches: list[list[dict]]) -> None:
        products = [product for batch in batches for product in batch]
        load_into_duckdb(products, DB_PATH)

    fetched = fetch.expand(category=DEFAULT_CATEGORIES)
    load(fetched)


nutrition_facts_ingestion()
