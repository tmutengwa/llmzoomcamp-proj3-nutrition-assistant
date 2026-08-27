"""LLM-answer evaluation: compare two system-prompt variants for the agent
using an LLM judge (gpt-4o-mini) scoring groundedness, correctness, and
conciseness 1-5 for each answer. Requires OPENAI_API_KEY.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import duckdb

from agent.agent import SYSTEM_PROMPT as PROMPT_A
from agent.agent import answer_question
from eval.eval_questions import EVAL_QUESTIONS

# A leaner variant: no explicit "never invent" instruction, to test whether
# the guardrail language in PROMPT_A actually earns its keep.
PROMPT_B = """You are a nutrition-facts assistant with access to \
search_products, get_product, compare_products, and filter_products tools. \
Use them to answer the user's question about food products. Keep answers \
concise and cite numbers per 100g when relevant."""

JUDGE_MODEL = "gpt-4o-mini"

JUDGE_PROMPT = """You are grading an assistant's answer to a nutrition question.

Question: {question}

Assistant's answer: {answer}

Tool calls the assistant made (its only source of ground truth): {tool_calls}

Score the answer from 1-5 on each axis:
- groundedness: does every factual claim trace back to the tool_calls data \
(5), or does it state facts not present there / hallucinate a product (1)?
- correctness: does it correctly answer what was asked, including correctly \
saying "not found" when the tools returned nothing relevant (5 vs 1)?
- conciseness: is it appropriately brief without unnecessary padding (5) or \
rambling/repetitive (1)?

Respond with ONLY a JSON object: {{"groundedness": int, "correctness": int, "conciseness": int}}"""


def _judge_client():
    from openai import OpenAI

    return OpenAI(api_key=os.environ["OPENAI_API_KEY"])


def judge_answer(question: str, answer: str, tool_calls: list[dict]) -> dict:
    client = _judge_client()
    prompt = JUDGE_PROMPT.format(
        question=question, answer=answer, tool_calls=json.dumps(tool_calls, default=str)
    )
    resp = client.chat.completions.create(
        model=JUDGE_MODEL,
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
    )
    return json.loads(resp.choices[0].message.content)


def evaluate_prompt(con, system_prompt: str, questions: list[str]) -> list[dict]:
    results = []
    for question in questions:
        result = answer_question(con, question, system_prompt=system_prompt)
        scores = judge_answer(question, result["answer"], result["tool_calls"])
        results.append({"question": question, "answer": result["answer"], "scores": scores})
        print(f"  {question[:50]:50s} {scores}")
    return results


def summarize(results: list[dict]) -> dict:
    axes = ["groundedness", "correctness", "conciseness"]
    return {
        axis: sum(r["scores"][axis] for r in results) / len(results) for axis in axes
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db-path", default="data/off_products.duckdb")
    parser.add_argument("--out", default="eval/results/llm_eval.json")
    args = parser.parse_args()

    con = duckdb.connect(args.db_path, read_only=True)

    print("Evaluating PROMPT_A (guardrailed)...")
    results_a = evaluate_prompt(con, PROMPT_A, EVAL_QUESTIONS)
    print("\nEvaluating PROMPT_B (lean)...")
    results_b = evaluate_prompt(con, PROMPT_B, EVAL_QUESTIONS)
    con.close()

    summary = {"prompt_a": summarize(results_a), "prompt_b": summarize(results_b)}
    output = {"summary": summary, "prompt_a_results": results_a, "prompt_b_results": results_b}

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(output, indent=2))
    print(f"\nWrote results to {args.out}")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
