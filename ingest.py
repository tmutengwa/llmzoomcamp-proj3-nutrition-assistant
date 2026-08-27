"""Manual/local CLI entry point for Open Food Facts ingestion.

For automated, scheduled ingestion see dags/nutrition_ingestion_dag.py,
which runs under Airflow (docker compose up) and calls the same
off_ingest.core functions used here.

Usage:
    python ingest.py
    python ingest.py --categories breakfast-cereals snacks --max-per-category 200
"""

import argparse
from pathlib import Path

from off_ingest.core import DEFAULT_CATEGORIES, fetch_category, load_into_duckdb


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--categories", nargs="+", default=DEFAULT_CATEGORIES,
        help="Open Food Facts category slugs to pull, e.g. breakfast-cereals",
    )
    parser.add_argument(
        "--max-per-category", type=int, default=500,
        help="Max products to keep per category",
    )
    parser.add_argument(
        "--db-path", default="data/off_products.duckdb",
        help="Output DuckDB file path",
    )
    args = parser.parse_args()

    all_products = []
    for category in args.categories:
        print(f"Fetching category: {category}")
        all_products.extend(fetch_category(category, args.max_per_category))

    load_into_duckdb(all_products, Path(args.db_path))


if __name__ == "__main__":
    main()
