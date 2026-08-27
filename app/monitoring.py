"""User feedback capture + aggregate stats for the monitoring dashboard."""

from __future__ import annotations

import uuid

import duckdb

FEEDBACK_SCHEMA = """
CREATE TABLE IF NOT EXISTS feedback (
    id VARCHAR PRIMARY KEY,
    question VARCHAR,
    answer VARCHAR,
    rating VARCHAR,  -- 'up' or 'down'
    comment VARCHAR,
    created_at TIMESTAMP DEFAULT current_timestamp
)
"""


def ensure_feedback_table(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(FEEDBACK_SCHEMA)


def log_feedback(
    con: duckdb.DuckDBPyConnection,
    question: str,
    answer: str,
    rating: str,
    comment: str | None = None,
) -> str:
    ensure_feedback_table(con)
    feedback_id = str(uuid.uuid4())
    con.execute(
        "INSERT INTO feedback (id, question, answer, rating, comment) VALUES (?, ?, ?, ?, ?)",
        [feedback_id, question, answer, rating, comment],
    )
    return feedback_id


def get_stats(con: duckdb.DuckDBPyConnection) -> dict:
    ensure_feedback_table(con)
    total = con.execute("SELECT COUNT(*) FROM feedback").fetchone()[0]
    by_rating = dict(
        con.execute("SELECT rating, COUNT(*) FROM feedback GROUP BY 1").fetchall()
    )
    by_day = con.execute(
        """
        SELECT date_trunc('day', created_at)::VARCHAR AS day, COUNT(*)
        FROM feedback GROUP BY 1 ORDER BY 1
        """
    ).fetchall()
    recent = con.execute(
        """
        SELECT question, answer, rating, comment, created_at::VARCHAR
        FROM feedback ORDER BY created_at DESC LIMIT 20
        """
    ).fetchall()
    return {
        "total_feedback": total,
        "up": by_rating.get("up", 0),
        "down": by_rating.get("down", 0),
        "by_day": [{"day": d, "count": c} for d, c in by_day],
        "recent": [
            {"question": q, "answer": a, "rating": r, "comment": c, "created_at": t}
            for q, a, r, c, t in recent
        ],
    }
