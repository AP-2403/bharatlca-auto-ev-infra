"""Hosted API (docs/deploy.md): the whole API under /api, for the web app served from the same address.

    uvicorn api.hosted:app --host 0.0.0.0 --port $PORT          (deploy/api/Dockerfile)

The web app is built with VITE_API_BASE=/api and served by the host's static file service (Vercel); the host sends
/api/... to this app with the path unchanged. One address for both keeps the session cookie first-party (SameSite
lax, no CORS). Unlike api/offline.py this app serves no web files: anything outside /api is a 404.

Assumptions:
  A-DEP-05  Deployment shape: the web app as static files on Vercel; the API as the same Docker image the project
            already tests (deploy/api/Dockerfile: every runtime dependency, every page working), run by Vercel
            as a container service of the same project; data in Neon PostgreSQL (Singapore, the Neon region
            nearest India). The engine keeps its model and results in the memory of a running copy, so a fresh
            copy builds the model once (about a second from the committed snapshots, A-DEP-09; measured in
            docs/deploy.md) and later calculations are faster still.
  A-DEP-06  The API answers at BHARATLCA_API_PREFIX (default /api) and nowhere else, apart from GET / (a plain
            status for the host's health check). Interactive API documentation stays at /api/docs.
  A-DEP-07  A running copy of the hosted API keeps no files: what it writes is lost when the host stops it (Vercel
            stops an idle copy after 5 minutes). Everything a visitor or admin saves goes to PostgreSQL, and the
            API writes files in two places only, both under /tmp (deploy/api/Dockerfile). (1) Publishing a release
            (Contribute step 5) writes the released templates to a folder the calculation engine reads
            (BHARATLCA_CONTRIB_DIR, /tmp/contrib). The release, its submissions and their data stay in the database
            and in the database explorer; every copy writes the released templates from the database to that
            folder when it starts (ingestion.contribute.sync_released), so all copies calculate with every release
            published before they started; a release published later reaches another running copy when it restarts. (2) A provenance sign-off appends its row to the sign-off file
            (BHARATLCA_SIGNOFFS_FILE, /tmp/signoffs.csv). The approval itself (provenance.approver and the audit
            log) is in the database; the file is only the copy a local rebuild re-applies, so on the hosted site it
            is lost with the running copy and a rebuild of the hosted database does not bring the sign-off back.
"""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from api.main import app as api_app
from api.main import platform

log = logging.getLogger("bharatlca.hosted")


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    # A mounted app's own lifespan does not run, so the API's start-up (logs, connection pools, warm-up) runs here.
    async with platform():
        # A-DEP-07: a new copy starts with an empty /tmp, so it fetches the released templates from the database.
        try:
            from db.connect import connect
            from ingestion import contribute as ct
            with connect() as c:
                log.info("released templates loaded: %d", len(ct.sync_released(c)))
        except Exception:                               # the API must still start without them
            log.exception("could not load released templates at start-up")
        yield

PREFIX = "/" + os.environ.get("BHARATLCA_API_PREFIX", "/api").strip("/")

app = FastAPI(title="BharatLCA-Auto (hosted)", docs_url=None, redoc_url=None, openapi_url=None, lifespan=_lifespan)


@app.get("/", include_in_schema=False)
def root():
    return {"status": "ok", "api": PREFIX}


app.mount(PREFIX, api_app)
