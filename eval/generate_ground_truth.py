"""Build a retrieval ground-truth set: (query, expected product code) pairs.

Queries are generated deterministically from product data via templates —
no LLM call required — so retrieval evaluation has no dependency on API
availability. This mirrors how a user would actually phrase a search
("low sugar Chocapic", "what's in Alpro oat milk") rather than testing
against the raw product name alone.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import duckdb

TEMPLATES = [
    "{name}",
    "nutrition facts for {name}",
    "how much sugar is in {name}",
    "{brand} {name}",
    "is {name} healthy",
    "ingredients in {name}",
    "{name} calories",
]

SEED = 42


def generate_ground_truth(db_path: str, n: int, seed: int = SEED) -> list[dict]:
    con = duckdb.connect(db_path, read_only=True)
    rows = con.execute(
        "SELECT code, product_name, brands FROM products WHERE product_name IS NOT NULL"
    ).fetchall()
    con.close()

    rng = random.Random(seed)
    sample = rng.sample(rows, min(n, len(rows)))

    ground_truth = []
    for code, name, brands in sample:
        template = rng.choice(TEMPLATES)
        query = template.format(name=name, brand=(brands or "").split(",")[0].strip())
        ground_truth.append({"query": query.strip(), "expected_code": code})
    return ground_truth


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db-path", default="data/off_products.duckdb")
    parser.add_argument("--n", type=int, default=80)
    parser.add_argument("--out", default="eval/ground_truth.json")
    args = parser.parse_args()

    gt = generate_ground_truth(args.db_path, args.n)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(gt, indent=2))
    print(f"Wrote {len(gt)} ground-truth queries to {args.out}")
