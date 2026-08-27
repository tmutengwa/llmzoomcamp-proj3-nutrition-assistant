"""Tool-calling agent: answers nutrition questions grounded in the product
DB by letting the LLM call search/lookup/compare/filter tools rather than
relying on its own knowledge of specific products.
"""

from __future__ import annotations

import json
import os

import duckdb

from agent.tools import TOOL_FUNCTIONS, TOOL_SCHEMAS

CHAT_MODEL = "gpt-4o-mini"
MAX_TOOL_ROUNDS = 4

SYSTEM_PROMPT = """You are a nutrition-facts assistant. You answer questions \
about food products using ONLY the search_products, get_product, \
compare_products, and filter_products tools — never invent nutrition facts \
or product names from your own knowledge.

Ground every claim in tool results. If the tools don't return a matching \
product, say so instead of guessing. Cite specific numbers (per 100g) when \
comparing or filtering. Keep answers concise."""


def _client():
    from openai import OpenAI

    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set.")
    return OpenAI(api_key=api_key)


def answer_question(
    con: duckdb.DuckDBPyConnection, question: str, system_prompt: str = SYSTEM_PROMPT
) -> dict:
    """Run the tool-calling loop for one question. Returns
    {"answer": str, "tool_calls": [{"name", "arguments", "result"}]}.
    """
    client = _client()
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": question},
    ]
    trace = []

    for _ in range(MAX_TOOL_ROUNDS):
        resp = client.chat.completions.create(
            model=CHAT_MODEL,
            messages=messages,
            tools=TOOL_SCHEMAS,
        )
        message = resp.choices[0].message

        if not message.tool_calls:
            return {"answer": message.content, "tool_calls": trace}

        messages.append(message.model_dump(exclude_unset=True))
        for call in message.tool_calls:
            args = json.loads(call.function.arguments or "{}")
            fn = TOOL_FUNCTIONS[call.function.name]
            result = fn(con, **args)
            trace.append({"name": call.function.name, "arguments": args, "result": result})
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(result, default=str),
                }
            )

    return {
        "answer": "I wasn't able to find a grounded answer within the tool-call budget.",
        "tool_calls": trace,
    }
