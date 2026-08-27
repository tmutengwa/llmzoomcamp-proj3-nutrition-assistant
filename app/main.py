"""FastAPI interface: chat endpoint backed by the tool-calling agent, plus
feedback capture and a monitoring dashboard.

Runs the same on Render (uvicorn, see deploy/Dockerfile) and AWS Lambda
(via the Mangum ASGI adapter, see deploy/lambda_handler.py) — no
framework-specific code lives here.
"""

from __future__ import annotations

import hmac
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

load_dotenv()

from agent.agent import answer_question
from app.admin import refresh as run_refresh
from app.db import get_connection
from app.monitoring import get_stats, log_feedback

ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN")

STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(title="Nutrition Facts Assistant")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class AskRequest(BaseModel):
    question: str


class AskResponse(BaseModel):
    question: str
    answer: str
    tool_calls: list[dict]


class FeedbackRequest(BaseModel):
    question: str
    answer: str
    rating: str  # "up" | "down"
    comment: str | None = None


class RefreshResponse(BaseModel):
    fetched: int
    embedded: int
    total_products: int
    failed_categories: list[str]


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/dashboard")
def dashboard():
    return FileResponse(STATIC_DIR / "dashboard.html")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest):
    if not req.question.strip():
        raise HTTPException(400, "question must not be empty")
    con = get_connection()
    try:
        result = answer_question(con, req.question)
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    finally:
        con.close()
    return AskResponse(question=req.question, answer=result["answer"], tool_calls=result["tool_calls"])


@app.post("/feedback")
def feedback(req: FeedbackRequest):
    if req.rating not in ("up", "down"):
        raise HTTPException(400, "rating must be 'up' or 'down'")
    con = get_connection()
    try:
        feedback_id = log_feedback(con, req.question, req.answer, req.rating, req.comment)
    finally:
        con.close()
    return {"id": feedback_id}


@app.get("/stats")
def stats():
    con = get_connection()
    try:
        return get_stats(con)
    finally:
        con.close()


@app.post("/admin/refresh", response_model=RefreshResponse)
def admin_refresh(x_admin_token: str | None = Header(default=None)):
    """Pull a bounded batch of fresh products and (re-)embed them, against
    this instance's own DB_PATH/disk. Meant to be called by the Render Cron
    Job (deploy/trigger_refresh.py) — see the comment in render.yaml for why
    the cron job doesn't touch the DB file directly. Runs synchronously
    in-request, so it's intentionally kept bounded (app/admin.py).
    """
    if not ADMIN_TOKEN or not x_admin_token or not hmac.compare_digest(x_admin_token, ADMIN_TOKEN):
        raise HTTPException(403, "forbidden")
    try:
        return run_refresh()
    except RuntimeError as e:
        raise HTTPException(503, str(e))
