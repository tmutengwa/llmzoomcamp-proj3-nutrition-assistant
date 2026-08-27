"""Render Cron Job entry point: calls the running web service's
/admin/refresh over HTTP rather than touching data/off_products.duckdb
directly.

Render Cron Jobs run in their own container with their own (optional)
disk — they can't mount the web service's disk. So instead of the cron
job re-running ingest.py against a DB file the deployed app would never
see, it just POSTs to /admin/refresh; the running app (which owns the
disk) does the actual fetch/load/embed. See app/admin.py and the
/admin/refresh handler in app/main.py.

APP_URL must be the service's public URL (e.g.
https://nutrition-facts-assistant-zivk.onrender.com), set manually in the
Render dashboard once the web service exists. render.yaml originally tried
to derive this via fromService's `property: host`, but that resolves to
Render's internal hostname, which doesn't terminate TLS on 443 the way the
public edge does — https requests to it get connection-refused.
"""

from __future__ import annotations

import os
import sys

import requests

REQUEST_TIMEOUT_SECONDS = 600  # a full bounded refresh (5 categories, retries) can take minutes


def main() -> int:
    app_url = os.environ["APP_URL"].rstrip("/")
    admin_token = os.environ["ADMIN_TOKEN"]

    url = f"{app_url}/admin/refresh"
    resp = requests.post(
        url, headers={"X-Admin-Token": admin_token}, timeout=REQUEST_TIMEOUT_SECONDS
    )
    print(f"POST {url} -> {resp.status_code}")
    print(resp.text)
    resp.raise_for_status()
    return 0


if __name__ == "__main__":
    sys.exit(main())
