"""AWS Lambda entry point: wraps the FastAPI app with Mangum.

Included as an alternative/serverless deployment path (see deploy/template.yaml)
— Render (render.yaml, at repo root) is the actual deployment target for
this project.

Lambda's deployment package/image filesystem is read-only, but DuckDB needs
a writable file for feedback inserts (app/monitoring.py). On cold start we
copy the bundled product DB into /tmp (writable, but ephemeral — wiped
whenever Lambda recycles the execution environment) and point DB_PATH at
that copy. That makes this fine for serving /ask (stateless, reads only),
but feedback logged through a Lambda deployment won't persist reliably
across cold starts. For durable monitoring data, run the app on Render
instead, or swap app/monitoring.py to write to DynamoDB/RDS.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

BUNDLED_DB = Path(__file__).resolve().parent.parent / "data" / "off_products.duckdb"
RUNTIME_DB = Path("/tmp/off_products.duckdb")

if not RUNTIME_DB.exists():
    shutil.copy(BUNDLED_DB, RUNTIME_DB)
os.environ["DB_PATH"] = str(RUNTIME_DB)

from mangum import Mangum  # noqa: E402

from app.main import app  # noqa: E402

handler = Mangum(app)
