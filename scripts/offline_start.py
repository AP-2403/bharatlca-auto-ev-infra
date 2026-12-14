"""Start the offline demo (docker-compose.offline.yml): wait for PostgreSQL, seed the CS-A catalogue on first start,
then serve the dashboard and API on port 8080 and warm the result caches in the background so the first clicks of
the demo are instant (PDF §6.3: "Offline Docker build, cached results").

    python scripts/offline_start.py

Every API route needs a sign-in, so the warm-up signs in as a guest first. Set BHARATLCA_DEMO_ADMIN_EMAIL and
BHARATLCA_DEMO_ADMIN_PASSWORD to have a presenter admin made on start (needed for the Review queue). The first start
also puts the recorded AI extraction runs in the review queue (load_review_queue), so the queue has values waiting.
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


class _Session:
    """A guest session for the warm-up: every engine route needs a session (A-AUTH-07), so the warm-up signs in
    as a guest first, exactly like the "Continue as a guest" button, and sends the cookie with each request."""

    def __init__(self, base: str, opener=urllib.request.urlopen):
        self.base, self.opener, self.cookie = base, opener, ""

    def sign_in(self) -> None:
        req = urllib.request.Request(self.base + "/auth/guest", b"{}", {"content-type": "application/json"})
        with self.opener(req, timeout=30) as r:
            for header in r.headers.get_all("set-cookie") or []:
                self.cookie = header.split(";", 1)[0]       # "bharatlca_session=<token>"; kept even if marked Secure
        if not self.cookie:
            raise RuntimeError("the server did not start a guest session")

    def call(self, path: str, body: dict | None = None, timeout: int = 600):
        import json
        headers = {"cookie": self.cookie}
        data = None
        if body is not None:
            data, headers["content-type"] = json.dumps(body).encode(), "application/json"
        req = urllib.request.Request(self.base + path, data, headers)
        with self.opener(req, timeout=timeout) as r:
            return json.load(r)

    def sign_out(self) -> None:
        try:
            req = urllib.request.Request(self.base + "/auth/logout", b"", {"cookie": self.cookie})
            self.opener(req, timeout=10).read()
        except OSError:
            pass


def warm(base: str | None = None, *, gaps: bool = True, opener=urllib.request.urlopen) -> int:
    """Request what the demo shows first; the API keeps models and results in process caches. Every step is
    tried on its own and reported in one plain line, so one failure never stops the rest. Returns the number of
    steps that failed (0 = all warm) and always prints the closing line the README tells the presenter to wait for."""
    base = base or f"http://127.0.0.1:{PORT}/api"
    for _ in range(60):
        try:
            opener(f"{base}/health", timeout=2).read()
            break
        except OSError:
            time.sleep(1)
    t0, failed = time.time(), 0
    session = _Session(base, opener)

    def step(label: str, fn, *args) -> object:
        nonlocal failed
        t = time.time()
        try:
            out = fn(*args)
            print(f"warm-up: {label} ... done in {time.time() - t:.0f} s", flush=True)
            return out
        except Exception as e:  # noqa: BLE001  one slow or failing view must not stop the others
            failed += 1
            print(f"warm-up: {label} ... skipped ({type(e).__name__}: {e})", flush=True)
            return None

    step("signing in as a guest", session.sign_in)
    if not session.cookie:
        print("warm-up skipped: guest sign-in is switched off on this site, so the first views will be slower. "
              "Switch it on in Settings, or just wait for each view to load once.", flush=True)
        print(f"warm-up done in {time.time() - t0:.0f} s (nothing warmed)", flush=True)
        return failed
    cars = step("listing the vehicles", session.call, "/vehicles") or []
    alts = lambda st, y: [{"label": v["name"], "vehicle_id": v["id"], "scenario": {"state": st, "purchase_year": y}}
                          for v in cars[:4]]
    if cars:
        for st in DEMO_STATES:
            for y in (2026, 2030):
                step(f"Compare for {st} {y}", session.call, "/compare", {"alternatives": alts(st, y)})
                step(f"plain-language notes for {st} {y}", session.call, "/insights", {"alternatives": alts(st, y)})
        for v in cars:
            step(f"Assess {v['name']}", session.call, "/assess",
                 {"vehicle_id": v["id"], "scenario": {"state": DEMO_STATES[0], "purchase_year": 2026}})
    step("Battery", session.call, "/battery", {})
    step("State map", session.call, "/map", {"metric": "grid_ef", "year": 2026})
    if gaps:
        for cs in ("CS-A", "CS-B"):                 # Sobol indices behind the data-gap ranking (Data quality page)
            step(f"data gaps {cs} (this can take a minute)", session.call, f"/quality/gaps?case_study={cs}")
    session.sign_out()
    print(f"warm-up done in {time.time() - t0:.0f} s" + (f" ({failed} step(s) skipped)" if failed else ""), flush=True)
    return failed


def make_demo_admin() -> None:
    """Optional: a presenter account with full access, made from BHARATLCA_DEMO_ADMIN_EMAIL and
    BHARATLCA_DEMO_ADMIN_PASSWORD (the Review queue needs an admin; guests cannot open it). Repeatable."""
    email, password = os.environ.get("BHARATLCA_DEMO_ADMIN_EMAIL", "").strip(), os.environ.get("BHARATLCA_DEMO_ADMIN_PASSWORD", "")
    if not email or not password:
        return
    r = subprocess.run([sys.executable, "-m", "api.auth", "create-admin", "--email", email, "--name", "Presenter"],
                       input=password + "\n", text=True, capture_output=True, check=False)
    print(f"presenter account {email}: " + ("ready" if r.returncode == 0 else
          "not made (" + (r.stderr.strip() or "see the log") + ")"), flush=True)


def load_review_queue() -> int:
    """Put the recorded AI extraction runs (curation/runs/*-gemini.json) in the review queue, so the Review queue
    of the demo has values waiting. A replay needs no PDF, no key and no network (curation/pipeline.py). A run
    whose values are already queued adds nothing; a run that cannot be loaded is reported and skipped."""
    import json
    from pathlib import Path

    from curation import pipeline, queue
    from db.connect import connect
    n = 0
    with connect() as conn:
        for f in sorted(Path(pipeline.RUNS).glob("*-gemini.json")):
            try:
                n += queue.load(conn, pipeline.replay(json.loads(f.read_text())))
            except Exception as e:  # noqa: BLE001  one run must not stop the demo from starting
                print(f"review queue: {f.name} skipped ({type(e).__name__}: {e})", flush=True)
    print(f"review queue: {n} values waiting for review", flush=True)
    return n


def main() -> int:
    wait_db()
    if not seeded():
        print("first start: seeding the CS-A catalogue", flush=True)
        subprocess.run([sys.executable, "-m", "db.seed.seed", "--reset", "--cs-a"], check=True)
        try:
            load_review_queue()
        except Exception as e:  # noqa: BLE001  the demo starts without a review queue rather than not at all
            print(f"review queue: not loaded ({type(e).__name__}: {e})", flush=True)
    # reader login, grants and search index for the database explorer; repeatable, and needed on a database
    # that was seeded by an older image
    subprocess.run([sys.executable, "-m", "db.migrate"], check=True)
    make_demo_admin()
    threading.Thread(target=warm, daemon=True).start()
    os.environ.setdefault("BHARATLCA_SNAPSHOT_MODE", "serve")    # committed snapshots only (A-DEP-09)
    import uvicorn
    uvicorn.run("api.offline:app", host="0.0.0.0", port=PORT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
