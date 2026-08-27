"""Render Cron Job entry point: calls the running web service's
/admin/refresh over HTTP rather than touching data/off_products.duckdb
directly.

Render Cron Jobs run in their own container with their own (optional)
disk — they can't mount the web service's disk. So instead of the cron
job re-running ingest.py against a DB file the deployed app would never
see, it just POSTs to /admin/refresh; the running app (which owns the
disk) does the actual fetch/load/embed. See app/admin.py and the
/admin/refresh handler in app/main.py.
"""

from __future__ import annotations

import os
import sys

import requests

REQUEST_TIMEOUT_SECONDS = 600  # a full bounded refresh (5 categories, retries) can take minutes


def main() -> int:
    app_host = os.environ["APP_HOST"]  # set via render.yaml's fromService
    admin_token = os.environ["ADMIN_TOKEN"]

    url = f"https://{app_host}/admin/refresh"
    resp = requests.post(
        url, headers={"X-Admin-Token": admin_token}, timeout=REQUEST_TIMEOUT_SECONDS
    )
    print(f"POST {url} -> {resp.status_code}")
    print(resp.text)
    resp.raise_for_status()
    return 0


if __name__ == "__main__":
    sys.exit(main())
