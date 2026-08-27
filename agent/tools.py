"""Tool implementations the agent can call, plus their OpenAI function-calling
schemas. Each tool queries DuckDB directly (products + product_embeddings) —
no network calls except the vector_search embedding lookup.
"""

from __future__ import annotations

import duckdb

from retrieval.search import hybrid_search

NUTRIENT_COLUMNS = [
    "energy_kcal_100g",
    "fat_100g",
    "saturated_fat_100g",
    "carbohydrates_100g",
    "sugars_100g",
    "fiber_100g",
    "proteins_100g",
    "salt_100g",
]

PRODUCT_COLUMNS = [
    "code",
    "product_name",
    "brands",
    "category",
    "ingredients_text",
    "quantity",
    "nutriscore_grade",
    *NUTRIENT_COLUMNS,
]


def search_products(con: duckdb.DuckDBPyConnection, query: str, limit: int = 5) -> list[dict]:
    """Find products matching a free-text description (e.g. "chocolate cereal",
    "dairy-free milk alternative"). Use this to locate a product before
    looking up its details, or to browse for something matching a description.
    """
    return hybrid_search(con, query, limit=limit)


def get_product(con: duckdb.DuckDBPyConnection, code: str) -> dict | None:
    """Look up full nutrition facts and ingredients for one product by its
    exact product code (from search_products results).
    """
    row = con.execute(
        f"SELECT {', '.join(PRODUCT_COLUMNS)} FROM products WHERE code = ?", [code]
    ).fetchone()
    if row is None:
        return None
    return dict(zip(PRODUCT_COLUMNS, row))


def compare_products(con: duckdb.DuckDBPyConnection, codes: list[str]) -> list[dict]:
    """Fetch nutrition facts for multiple products by code, for side-by-side
    comparison (e.g. "which has more fibre?").
    """
    return [p for code in codes if (p := get_product(con, code)) is not None]


def filter_products(
    con: duckdb.DuckDBPyConnection,
    category: str | None = None,
    max_sugar_100g: float | None = None,
    max_salt_100g: float | None = None,
    min_fiber_100g: float | None = None,
    min_protein_100g: float | None = None,
    limit: int = 10,
) -> list[dict]:
    """Filter products by category and/or nutrient thresholds per 100g
    (e.g. "snacks with less than 5g sugar per 100g", "high-fibre cereals").
    Omit any bound you don't need.
    """
    clauses, params = [], []
    if category:
        clauses.append("category = ?")
        params.append(category)
    if max_sugar_100g is not None:
        clauses.append("sugars_100g <= ?")
        params.append(max_sugar_100g)
    if max_salt_100g is not None:
        clauses.append("salt_100g <= ?")
        params.append(max_salt_100g)
    if min_fiber_100g is not None:
        clauses.append("fiber_100g >= ?")
        params.append(min_fiber_100g)
    if min_protein_100g is not None:
        clauses.append("proteins_100g >= ?")
        params.append(min_protein_100g)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)
    rows = con.execute(
        f"SELECT {', '.join(PRODUCT_COLUMNS)} FROM products {where} LIMIT ?", params
    ).fetchall()
    return [dict(zip(PRODUCT_COLUMNS, row)) for row in rows]


# --- OpenAI function-calling schemas -----------------------------------

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "search_products",
            "description": search_products.__doc__.strip(),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Free-text product description"},
                    "limit": {"type": "integer", "default": 5},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_product",
            "description": get_product.__doc__.strip(),
            "parameters": {
                "type": "object",
                "properties": {"code": {"type": "string"}},
                "required": ["code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_products",
            "description": compare_products.__doc__.strip(),
            "parameters": {
                "type": "object",
                "properties": {
                    "codes": {"type": "array", "items": {"type": "string"}, "minItems": 2},
                },
                "required": ["codes"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "filter_products",
            "description": filter_products.__doc__.strip(),
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "description": "breakfast-cereals, snacks, beverages, dairies, or plant-based-foods-and-beverages",
                    },
                    "max_sugar_100g": {"type": "number"},
                    "max_salt_100g": {"type": "number"},
                    "min_fiber_100g": {"type": "number"},
                    "min_protein_100g": {"type": "number"},
                    "limit": {"type": "integer", "default": 10},
                },
                "required": [],
            },
        },
    },
]

TOOL_FUNCTIONS = {
    "search_products": search_products,
    "get_product": get_product,
    "compare_products": compare_products,
    "filter_products": filter_products,
}
