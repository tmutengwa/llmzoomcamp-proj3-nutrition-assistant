"""FastAPI interface: chat endpoint backed by the tool-calling agent, plus
feedback capture and a monitoring dashboard.

Runs the same on Render (uvicorn, see deploy/Dockerfile) and AWS Lambda
(via the Mangum ASGI adapter, see deploy/lambda_handler.py) — no
framework-specific code lives here.
"""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

load_dotenv()

from agent.agent import answer_question
from app.db import get_connection
from app.monitoring import get_stats, log_feedback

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
