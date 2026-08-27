# Nutrition Facts Assistant

> LLM Zoomcamp project — end-to-end RAG/agent application.

## Status

All planned components are implemented and verified end-to-end with a real
`OPENAI_API_KEY`: ingestion, retrieval (text + vector + hybrid), the
tool-calling agent, both evaluation scripts, the FastAPI interface, and
monitoring. See the [evaluation criteria mapping](#evaluation-criteria-mapping)
below for where each rubric item lives, and [Retrieval
evaluation](#retrieval-evaluation) / [LLM-answer
evaluation](#llm-answer-evaluation) for actual numbers from this dataset.

The local dataset currently has 219 products across all 5 default
categories (a partial pull — see the [OFF reliability note](#a-note-on-open-food-facts-reliability)).
Larger runs just mean re-running ingestion with a higher
`--max-per-category`, then re-running `python -m retrieval.embeddings` for
the new rows.

## Problem statement

Reading nutrition labels and ingredient lists to answer everyday questions
("is this low in sugar?", "which of these two cereals has more fibre?",
"find a vegan alternative to X") is slow and error-prone, especially across
many products. This project builds an assistant that can search a large
product/nutrition database in natural language, compare products, and
answer nutrition questions grounded in real product data rather than
LLM guesswork.

## Dataset

[Open Food Facts](https://world.openfoodfacts.org/) — a free, open,
collaborative database of food products from around the world (product
name, brand, category, ingredients list, and per-100g nutrient values:
energy, fat, sugar, salt, fibre, protein, etc.). No authentication required.

- Product search API: `https://world.openfoodfacts.org/cgi/search.pl`
- Bulk export (JSONL/CSV dumps): `https://world.openfoodfacts.org/data`

This is a different dataset from the course FAQ and from this repo owner's
other projects (podcast transcripts, ASX stock data).

## Architecture

```
Open Food Facts API
        │
        ▼
 off_ingest/core.py ── ingest.py (CLI) / Airflow DAG (@daily, local dev)
        │
        ▼
 data/off_products.duckdb ── products table
        │
        ├──▶ retrieval/text_search.py    (DuckDB FTS / BM25)
        ├──▶ retrieval/embeddings.py     (OpenAI text-embedding-3-small
        │      → product_embeddings table)
        ├──▶ retrieval/vector_search.py  (list_cosine_similarity)
        └──▶ retrieval/search.py         (hybrid: reciprocal rank fusion)
                        │
                        ▼
                agent/tools.py           (search / get / compare / filter,
                                           each backed by the retrieval layer)
                        │
                        ▼
                agent/agent.py           (gpt-4o-mini tool-calling loop)
                        │
                        ▼
                app/main.py (FastAPI)
                ├── GET  /            chat UI            (app/static/index.html)
                ├── POST /ask         → agent.answer_question
                ├── POST /feedback    → app/monitoring.py → feedback table
                ├── GET  /stats       aggregate feedback stats
                ├── GET  /dashboard   monitoring dashboard (app/static/dashboard.html)
                └── POST /admin/refresh  → app/admin.py (bounded ingest + embed,
                                           token-protected; called by the Render
                                           Cron Job, see Deployment)

eval/
├── generate_ground_truth.py  template-based (query → expected product code)
├── retrieval_eval.py         hit_rate@k / MRR@k for text vs vector vs hybrid
├── eval_questions.py         hand-written open-ended questions
└── llm_eval.py                LLM-judge comparison of two agent system prompts
```

Everything — products, embeddings, and feedback — lives in one DuckDB file
(`data/off_products.duckdb`), so there's no separate vector DB or metrics
store to run. `app/db.py` opens a fresh connection per request; fine at
this project's scale (a single Render instance / low-concurrency Lambda),
not a design for high write concurrency.

## Core features

- **Ingestion** (`off_ingest/`, `ingest.py`, `dags/`): category-filtered
  pull from Open Food Facts, retried at both the request and Airflow-task
  level, deduped by product code on load. See below for details.
- **Hybrid retrieval** (`retrieval/`): BM25 keyword search and OpenAI-embedding
  vector search, merged via reciprocal rank fusion. Hybrid beats both
  individual methods on the generated ground-truth set (219-product
  dataset) — see [Retrieval evaluation](#retrieval-evaluation).
- **Tool-calling agent** (`agent/`): the LLM answers by calling
  `search_products`, `get_product`, `compare_products`, and
  `filter_products` against the DB rather than answering from its own
  knowledge — the system prompt explicitly forbids inventing facts.
- **Evaluation** (`eval/`): retrieval evaluation compares text/vector/hybrid
  on a template-generated ground-truth set (no LLM call needed to build
  it); LLM evaluation uses gpt-4o-mini as a judge to score two agent
  system-prompt variants on groundedness/correctness/conciseness.
- **Interface** (`app/`): FastAPI app — a chat page, a JSON `/ask` API,
  thumbs-up/down feedback capture, and a `/dashboard` monitoring page.
- **Monitoring** (`app/monitoring.py`): every thumbs-up/down (plus an
  optional comment) is logged to a `feedback` table; `/dashboard` shows
  totals, feedback-per-day, and a recent-feedback table.
- **Containerization**: `docker-compose.yml` runs the full local stack —
  Airflow (ingestion) plus the `app` service (interface), sharing
  `./data`. `deploy/Dockerfile` is the same image used in production.

## Ingestion pipeline (Airflow)

Ingestion is automated with [Apache Airflow](https://airflow.apache.org/)
(a workflow orchestrator: you define a DAG — a set of tasks and their
dependencies — as Python, and Airflow schedules, runs, retries, and logs
each task). The DAG (`dags/nutrition_ingestion_dag.py`) fetches products
for each category in parallel, then loads them all into DuckDB in one
task (DuckDB allows only one writer at a time, so category fetches are
parallelized but the write is not).

Shared fetch/normalize/load logic lives in `off_ingest/core.py` so both
the DAG and the manual CLI script use identical code.

Run it:

```bash
echo "AIRFLOW_UID=50000" > .env   # on macOS/Windows Docker Desktop; use `id -u` on native Linux
docker compose up airflow-init    # one-time: creates the metadata DB + admin user
docker compose up -d airflow-webserver airflow-scheduler postgres
```

Open http://localhost:8080 (user: `airflow`, password: `airflow`), unpause
`nutrition_facts_ingestion`, and trigger it — or let it run on its `@daily`
schedule. Output lands in `data/off_products.duckdb` (mounted into the
containers, so it's also readable from the host).

### A note on Open Food Facts reliability

Their free `/api/v2/search` endpoint returns transient `502`/`503`/`504`
errors fairly often for field-heavy paginated queries — in testing,
roughly 15-30% of individual requests failed this way (verified
independently with plain `curl`, so it's on their end, not this code). To
handle that:

- `fetch_category_page` in `off_ingest/core.py` retries a single failed
  page up to 4 times with exponential backoff before giving up.
- Each Airflow `fetch` task additionally retries up to 3 times at the
  task level (`default_args` in the DAG).
- Category fetches run one at a time (`max_active_tasks=1`) rather than
  in parallel, since bursts of concurrent requests make the transient
  errors more frequent.

If you still see a run fail, it's almost always OFF's API being
temporarily degraded rather than a bug — retry the DAG run, or wait a few
minutes. `load_into_duckdb` dedupes by product code, so partial/retried
runs never create duplicates. Note that `ingest.py`'s CLI path only calls
`load_into_duckdb` once, after *all* requested categories finish fetching
— if a later category fails outright, earlier categories fetched in that
same run are lost (not written yet). Work around it by re-running with
`--categories <just the failed one>`, or preferring the Airflow DAG, whose
per-category tasks each retry independently.

For a one-off local pull without Airflow:

```bash
pip install -r requirements.txt
python ingest.py --categories breakfast-cereals snacks --max-per-category 200
```

## Retrieval

```bash
python -m retrieval.embeddings          # embeds any product missing from product_embeddings
```

`retrieval/text_search.py` builds a DuckDB FTS (BM25) index over
`product_name`, `brands`, `categories`, `ingredients_text`.
`retrieval/vector_search.py` embeds the query with
`text-embedding-3-small` and ranks by `list_cosine_similarity` against
`product_embeddings`. `retrieval/search.py` fuses both rankings with
reciprocal rank fusion (`hybrid_search`) — no score-scale reconciliation
needed since RRF only uses rank position.

## Agent

`agent/agent.py` runs a standard OpenAI tool-calling loop (`gpt-4o-mini`,
up to 4 tool-call rounds) against the four tools in `agent/tools.py`. The
system prompt requires every claim to trace back to a tool result; if
nothing matches, the agent is expected to say so rather than invent a
product.

## Evaluation

### Retrieval evaluation

```bash
python eval/generate_ground_truth.py   # writes eval/ground_truth.json
python -m eval.retrieval_eval          # writes eval/results/retrieval_eval.json
```

(`retrieval_eval.py` and `llm_eval.py` import from `retrieval`/`agent`, so
run them as modules with `-m` from the repo root; `generate_ground_truth.py`
has no such import and can be run either way.)

`generate_ground_truth.py` builds (query, expected product code) pairs
from real product rows using query templates ("nutrition facts for
{name}", "how much sugar is in {name}", ...) — deterministic, no LLM call
needed, so this always runs regardless of API availability.
`retrieval_eval.py` then reports `hit_rate@5` and `mrr@5` for text,
vector, and hybrid search. Confirmed end-to-end on the current 219-product
dataset (60 generated queries):

| method | hit_rate@5 | mrr@5 |
|---|---|---|
| text | 0.967 | 0.878 |
| vector | 0.983 | 0.876 |
| hybrid | **0.983** | **0.926** |

Hybrid matches vector's hit rate but ranks the right product higher on
average (best MRR) — RRF benefits from text search's precision on
near-exact name matches and vector search's recall on paraphrased queries.

### LLM-answer evaluation

```bash
python -m eval.llm_eval                # writes eval/results/llm_eval.json
```

Runs `eval/eval_questions.py`'s open-ended questions through the agent
twice — once with the guardrailed system prompt (`agent/agent.py`'s
default, `PROMPT_A`) and once with a leaner variant (`eval/llm_eval.py`'s
`PROMPT_B`, no "never invent facts" instruction) — then scores each answer
1-5 on groundedness, correctness, and conciseness using `gpt-4o-mini` as a
judge. Confirmed results (8 questions):

| prompt | groundedness | correctness | conciseness |
|---|---|---|---|
| A (guardrailed) | 5.0 | **5.0** | 5.0 |
| B (lean) | 5.0 | 4.875 | 5.0 |

Both prompts stay grounded (the tools constrain what's answerable either
way), but the explicit guardrail in `PROMPT_A` measurably helps
correctness — worth keeping despite the extra system-prompt tokens.

## Interface

```bash
uvicorn app.main:app --reload --port 8000
```

- `/` — chat UI (ask a question, get a grounded answer, thumbs up/down it)
- `/dashboard` — monitoring dashboard (feedback totals, per-day chart,
  recent feedback)
- `/ask`, `/feedback`, `/stats`, `/health` — the underlying JSON API

Requires `OPENAI_API_KEY` in the environment (or `.env`, loaded via
`python-dotenv`) for `/ask` to work; `/`, `/dashboard`, `/feedback`,
`/stats`, and `/health` work without it.

## Monitoring

Every thumbs-up/down from the chat UI posts to `/feedback`, which inserts
into a `feedback` table in the same DuckDB file (`app/monitoring.py`).
`/dashboard` (`app/static/dashboard.html`) reads `/stats` and renders
total/up/down counts, a feedback-per-day bar chart, and a recent-feedback
table — enough to spot a prompt or retrieval regression from real usage
without a separate metrics stack.

## Deployment

Local dev uses `docker-compose.yml` (Airflow for ingestion + the `app`
service for the interface, both bind-mounting `./data`). Production runs
on **Render**; an AWS Lambda path is also documented as a serverless
alternative.

### Render (production target)

`render.yaml` (Blueprint) defines two services, both built from
`deploy/Dockerfile`:

```bash
# from the Render dashboard: New > Blueprint, point at this repo
```

- **`nutrition-facts-assistant`** (web) — the FastAPI app.
  `OPENAI_API_KEY` and `ADMIN_TOKEN` are left `sync: false` so Render
  prompts for them instead of storing them in git (`ADMIN_TOKEN` is a
  secret you pick — see below). A 1GB persistent disk is mounted at
  `/var/data` so `data/off_products.duckdb` (products, embeddings,
  feedback) survives deploys and restarts.
- **`nutrition-ingestion-cron`** (cron, daily @ 03:00 UTC) — keeps that
  data fresh. Render Cron Jobs can't mount another service's disk, so
  rather than running `ingest.py` itself (which would write to a DB file
  the web service never sees), it runs `deploy/trigger_refresh.py`, which
  just `POST`s to the web service's own `/admin/refresh` endpoint
  (`app/admin.py`) with `X-Admin-Token: $ADMIN_TOKEN`. The web service —
  which owns the disk — does the actual fetch/load/embed and returns a
  small JSON summary (`fetched`, `embedded`, `total_products`,
  `failed_categories`). Each run is a bounded top-up
  (`DEFAULT_MAX_PER_CATEGORY = 100` in `app/admin.py`), and per-category
  failures (OFF's 503s — see [the reliability
  note](#a-note-on-open-food-facts-reliability)) are skipped rather than
  losing the whole run. Set `ADMIN_TOKEN` to the same random value on both
  services, and set `APP_URL` on the cron job to the web service's public
  URL (e.g. `https://nutrition-facts-assistant-zivk.onrender.com`) once
  it's known — only available after the web service's first deploy, and
  specific to your instance (Render appends a random suffix on name
  collisions). An earlier version tried to derive this automatically via
  `fromService`'s `property: host`, but that resolves to Render's
  *internal* hostname, which doesn't terminate TLS on 443 — confirmed by
  an actual cron run failing with `ConnectionRefusedError`, not just a
  docs mismatch. Manual `APP_URL` is what `render.yaml` uses now.
- For a full/large pull instead of the bounded cron top-up, run a one-off
  Job against the web service (Render dashboard > Jobs, or the `render`
  CLI) so it executes against the same attached disk, e.g.
  `python ingest.py --max-per-category 500 && python -m retrieval.embeddings`.
  Verify the exact one-off-job invocation against current Render docs —
  that surface has evolved.

### AWS Lambda (alternative / serverless path)

`deploy/Dockerfile.lambda`, `deploy/lambda_handler.py`, and
`deploy/template.yaml` (AWS SAM) package the same FastAPI app behind
Lambda + API Gateway via [Mangum](https://mangum.io/):

```bash
sam build --template deploy/template.yaml
sam deploy --guided
```

Lambda's filesystem is read-only outside `/tmp`, so `lambda_handler.py`
copies the bundled `data/off_products.duckdb` into `/tmp` on cold start.
That makes this path fine for `/ask` (stateless reads), but `/tmp` is
wiped whenever Lambda recycles the execution environment, so
**feedback logged through the Lambda deployment won't persist reliably**
— use the Render deployment for durable monitoring data, or swap
`app/monitoring.py` to write to DynamoDB/RDS if you need feedback capture
to survive on Lambda too.

## Evaluation criteria mapping

| Rubric item | Where |
|---|---|
| Problem description | [Problem statement](#problem-statement) |
| Retrieval flow | `retrieval/search.py` (`hybrid_search`), wired into `agent/tools.py` |
| Retrieval evaluation | `eval/retrieval_eval.py`, multiple approaches (text/vector/hybrid) compared |
| LLM evaluation | `eval/llm_eval.py`, two prompts compared via LLM-judge |
| Interface | `app/main.py` + `app/static/` (FastAPI, chat UI) |
| Ingestion pipeline | `off_ingest/`, `dags/nutrition_ingestion_dag.py`, `ingest.py` |
| Monitoring | `app/monitoring.py` + `/dashboard` |
| Containerization | `docker-compose.yml`, `deploy/Dockerfile` |
| Reproducibility | this README; `requirements.txt`; `.env.example` |
| Deployment | `render.yaml` (Render, production), `deploy/template.yaml` (Lambda, alternative) |
