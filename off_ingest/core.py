"""Reusable Open Food Facts ingestion logic.

Shared by ingest.py (manual/local CLI run) and the Airflow DAG
(dags/nutrition_ingestion_dag.py), so both entry points fetch, normalize,
and load data the same way.
"""

import time
from pathlib import Path

import duckdb
import requests

OFF_SEARCH_URL = "https://world.openfoodfacts.org/api/v2/search"
USER_AGENT = "NutritionFactsAssistant/1.0 (LLM Zoomcamp project)"

FIELDS = [
    "code",
    "product_name",
    "brands",
    "categories",
    "ingredients_text",
    "quantity",
    "nutriscore_grade",
    "nutriments",
]

NUTRIENT_KEYS = [
    "energy-kcal_100g",
    "fat_100g",
    "saturated-fat_100g",
    "carbohydrates_100g",
    "sugars_100g",
    "fiber_100g",
    "proteins_100g",
    "salt_100g",
]

DEFAULT_CATEGORIES = [
    "breakfast-cereals",
    "snacks",
    "beverages",
    "dairies",
    "plant-based-foods-and-beverages",
]

PAGE_SIZE = 50  # smaller pages are less likely to trigger 503s on OFF's heavier nutriments-field queries
REQUEST_DELAY_SECONDS = 1.0  # be polite to OFF's shared API

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    code VARCHAR PRIMARY KEY,
    product_name VARCHAR,
    brands VARCHAR,
    category VARCHAR,
    categories VARCHAR,
    ingredients_text VARCHAR,
    quantity VARCHAR,
    nutriscore_grade VARCHAR,
    energy_kcal_100g DOUBLE,
    fat_100g DOUBLE,
    saturated_fat_100g DOUBLE,
    carbohydrates_100g DOUBLE,
    sugars_100g DOUBLE,
    fiber_100g DOUBLE,
    proteins_100g DOUBLE,
    salt_100g DOUBLE
)
"""


PAGE_RETRY_ATTEMPTS = 4
PAGE_RETRY_BACKOFF_SECONDS = 3  # doubles each attempt: 3s, 6s, 12s

RETRYABLE_STATUS_CODES = {502, 503, 504}


def fetch_category_page(category: str, page: int) -> dict:
    """Fetch one page, retrying on OFF's occasional transient 502/503/504s.

    Their public search API returns these intermittently under normal load
    (observed ~15-30% per-request failure rate for field-heavy queries), so
    without a retry here a multi-page category fetch would rarely complete.
    """
    params = {
        "categories_tags_en": category,
        "fields": ",".join(FIELDS),
        "page_size": PAGE_SIZE,
        "page": page,
    }
    delay = PAGE_RETRY_BACKOFF_SECONDS
    for attempt in range(1, PAGE_RETRY_ATTEMPTS + 1):
        resp = requests.get(
            OFF_SEARCH_URL,
            params=params,
            headers={"User-Agent": USER_AGENT},
            timeout=30,
        )
        if resp.status_code not in RETRYABLE_STATUS_CODES or attempt == PAGE_RETRY_ATTEMPTS:
            resp.raise_for_status()
            return resp.json()
        print(f"    page {page} got HTTP {resp.status_code}, retrying in {delay}s (attempt {attempt}/{PAGE_RETRY_ATTEMPTS})")
        time.sleep(delay)
        delay *= 2


def normalize_product(raw: dict, category: str) -> dict | None:
    code = raw.get("code")
    name = raw.get("product_name")
    ingredients = raw.get("ingredients_text")
    if not code or not name or not ingredients:
        return None

    nutriments = raw.get("nutriments") or {}
    record = {
        "code": code,
        "product_name": name.strip(),
        "brands": (raw.get("brands") or "").strip(),
        "category": category,
        "categories": (raw.get("categories") or "").strip(),
        "ingredients_text": ingredients.strip(),
        "quantity": (raw.get("quantity") or "").strip(),
        "nutriscore_grade": raw.get("nutriscore_grade"),
    }
    for key in NUTRIENT_KEYS:
        record[key.replace("-", "_")] = nutriments.get(key)
    return record


def fetch_category(category: str, max_products: int) -> list[dict]:
    products = []
    page = 1
    while len(products) < max_products:
        data = fetch_category_page(category, page)
        results = data.get("products", [])
        if not results:
            break
        for raw in results:
            record = normalize_product(raw, category)
            if record:
                products.append(record)
            if len(products) >= max_products:
                break
        print(f"  [{category}] page {page}: {len(products)}/{max_products} kept")
        if page >= data.get("page_count", page):
            break
        page += 1
        time.sleep(REQUEST_DELAY_SECONDS)
    return products


def load_into_duckdb(products: list[dict], db_path: Path) -> None:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    con.execute(SCHEMA)
    existing = {row[0] for row in con.execute("SELECT code FROM products").fetchall()}
    # A product can appear under more than one fetched category (e.g. both
    # "snacks" and "beverages"), so `products` itself can contain duplicate
    # codes even though none are in `existing` yet — executemany rejects two
    # rows with the same primary key in one batch, so dedupe within the
    # batch too, not just against what's already stored.
    new_products = list({p["code"]: p for p in products if p["code"] not in existing}.values())
    if new_products:
        columns = list(new_products[0].keys())
        placeholders = ", ".join("?" for _ in columns)
        con.executemany(
            f"INSERT INTO products ({', '.join(columns)}) VALUES ({placeholders})",
            [[p[c] for c in columns] for p in new_products],
        )
    total = con.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    con.close()
    skipped = len(products) - len(new_products)
    print(f"Inserted {len(new_products)} new products ({skipped} already present). Total in DB: {total}")
