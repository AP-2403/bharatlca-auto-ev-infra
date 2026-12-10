"""Start the offline demo (docker-compose.offline.yml): wait for PostgreSQL, seed the CS-A catalogue on first start,
then serve the dashboard and API on port 8080 and warm the result caches in the background so the first clicks of
the demo are instant (PDF §6.3: "Offline Docker build, cached results").

    python scripts/offline_start.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import urllib.request

PORT = int(os.environ.get("PORT", "8080"))
DEMO_STATES = ("IN-MH", "IN-KA", "IN-UP")


def wait_db(seconds: int = 120) -> None:
    import psycopg
    end = time.time() + seconds
    while True:
        try:
            with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=3):
                return
        except psycopg.OperationalError:
            if time.time() > end:
                raise
            time.sleep(2)


def seeded() -> bool:
    import psycopg
    with psycopg.connect(os.environ["DATABASE_URL"]) as c, c.cursor() as cur:
        cur.execute("SELECT to_regclass('public.vehicle') IS NOT NULL")
        if not cur.fetchone()[0]:
            return False
        cur.execute("SELECT count(*) FROM vehicle")
        return cur.fetchone()[0] > 0


def warm() -> None:
    """Request what the demo shows first; the API keeps models and results in process caches."""
    import json
    base = f"http://127.0.0.1:{PORT}/api"
    for _ in range(60):
        try:
            urllib.request.urlopen(f"{base}/health", timeout=2)
            break
        except OSError:
            time.sleep(1)

    def post(path: str, body: dict) -> None:
        req = urllib.request.Request(base + path, json.dumps(body).encode(), {"content-type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=600).read()
        except OSError as e:
            print(f"warm-up {path}: {e}", flush=True)

    t0 = time.time()
    cars = json.load(urllib.request.urlopen(f"{base}/vehicles", timeout=60))
    alts = lambda st, y: [{"label": v["name"], "vehicle_id": v["id"], "scenario": {"state": st, "purchase_year": y}}
                          for v in cars[:4]]
    for st in DEMO_STATES:
        for y in (2026, 2030):
            post("/compare", {"alternatives": alts(st, y)})
            post("/insights", {"alternatives": alts(st, y)})
    for v in cars:
        post("/assess", {"vehicle_id": v["id"], "scenario": {"state": DEMO_STATES[0], "purchase_year": 2026}})
    post("/battery", {})
    post("/map", {"metric": "grid_ef", "year": 2026})
    for cs in ("CS-A", "CS-B"):                     # Sobol indices behind the data-gap ranking (Data quality page)
        try:
            urllib.request.urlopen(f"{base}/quality/gaps?case_study={cs}", timeout=600).read()
        except OSError as e:
            print(f"warm-up gaps {cs}: {e}", flush=True)
    print(f"warm-up done in {time.time() - t0:.0f} s", flush=True)


def main() -> int:
    wait_db()
    if not seeded():
        print("first start: seeding the CS-A catalogue", flush=True)
        subprocess.run([sys.executable, "-m", "db.seed.seed", "--reset", "--cs-a"], check=True)
    # reader login, grants and search index for the database explorer; repeatable, and needed on a database
    # that was seeded by an older image
    subprocess.run([sys.executable, "-m", "db.migrate"], check=True)
    threading.Thread(target=warm, daemon=True).start()
    import uvicorn
    uvicorn.run("api.offline:app", host="0.0.0.0", port=PORT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
