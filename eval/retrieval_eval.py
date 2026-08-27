"""Compare text (BM25), vector, and hybrid retrieval on the ground-truth set.

Metrics: hit_rate@k (was the expected product anywhere in the top k?) and
MRR@k (mean reciprocal rank of the expected product). Requires
product_embeddings to already be populated (retrieval/embeddings.py) for
the vector/hybrid rows to be meaningful.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb

from retrieval.search import hybrid_search
from retrieval.text_search import ensure_fts_index, text_search
from retrieval.vector_search import vector_search

K = 5

METHODS = {
    "text": text_search,
    "vector": vector_search,
    "hybrid": hybrid_search,
}


def evaluate_method(con, search_fn, ground_truth: list[dict], k: int = K) -> dict:
    hits, reciprocal_ranks = 0, []
    for item in ground_truth:
        results = search_fn(con, item["query"], limit=k)
        codes = [r["code"] for r in results]
        if item["expected_code"] in codes:
            hits += 1
            rank = codes.index(item["expected_code"]) + 1
            reciprocal_ranks.append(1.0 / rank)
        else:
            reciprocal_ranks.append(0.0)
    n = len(ground_truth)
    return {
        "hit_rate@k": hits / n if n else 0.0,
        "mrr@k": sum(reciprocal_ranks) / n if n else 0.0,
        "k": k,
        "n": n,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db-path", default="data/off_products.duckdb")
    parser.add_argument("--ground-truth", default="eval/ground_truth.json")
    parser.add_argument("--out", default="eval/results/retrieval_eval.json")
    args = parser.parse_args()

    ground_truth = json.loads(Path(args.ground_truth).read_text())
    con = duckdb.connect(args.db_path)  # not read_only: (re)builds the FTS index
    ensure_fts_index(con)

    results = {}
    for name, fn in METHODS.items():
        print(f"Evaluating {name} search over {len(ground_truth)} queries...")
        results[name] = evaluate_method(con, fn, ground_truth)
        print(f"  {results[name]}")
    con.close()

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(results, indent=2))
    print(f"\nWrote results to {args.out}")
    print("\n| method | hit_rate@5 | mrr@5 |")
    print("|---|---|---|")
    for name, r in results.items():
        print(f"| {name} | {r['hit_rate@k']:.3f} | {r['mrr@k']:.3f} |")


if __name__ == "__main__":
    main()
