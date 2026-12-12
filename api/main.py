"""The BharatLCA-Auto API: the app, its start-up, its middleware and its routers (contracts/api/openapi.yaml).

The routes live in modules by area; this file only puts them together, in this order:

    api/routers/meta.py         health, readiness, release record, sources, documents, states, landing showcase
    api/routers/provenance.py   trace of a value, processes, source sign-off
    api/routers/engine.py       vehicles, assess, compare, grid factors, map, insights, battery, PCF summaries
    api/routers/quality.py      quality summary, data-gap ranking (JSON and CSV)
    api/routers/contribute.py   templates, the five contribution steps, releases
    api/routers/vault.py        N8 confidential supplier vault
    api/routers/review.py       N3 review queue of AI-extracted values
    api/routers/exports.py      openLCA export
    api/auth.py, dbexplorer.py, settings.py, account.py, admin.py: sign-in, /db, /site, /me, /admin

Engine work: api/service.py. Errors: api/errors.py; words: api/messages.py; small helpers: api/http.py;
the request pipeline: api/middleware.py and api/ratelimit.py (docs/api_conventions.md).
"""
from __future__ import annotations

import logging
import os
import re
import sys
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from api import account, admin, auth, dbexplorer, errors, middleware, ratelimit, service, settings
from api.routers import contribute, engine, exports, meta, provenance, quality, review, vault

# Kept here for the modules and tests that reach them through api.main.
from api.routers.contribute import _admin_or_none, recorded_label  # noqa: F401  (a dependency key in tests)
from api.routers.meta import clear_showcase, release, showcase  # noqa: F401
from api.routers.provenance import trace  # noqa: F401
from db import connect as dbc

log = logging.getLogger("bharatlca.api")
CONTRACT = Path(__file__).resolve().parents[1] / "contracts" / "api" / "openapi.yaml"


def contract_version() -> str:
    """info.version of contracts/api/openapi.yaml: one place says which contract this API implements."""
    try:
        m = re.search(r'^\s+version:\s*"?([0-9][^"\s]*)"?\s*$', CONTRACT.read_text(), re.MULTILINE)
    except OSError:
        m = None
    return m.group(1) if m else "0.0.0"


def _flag(name: str, default: bool) -> bool:
    v = os.environ.get(name, "").strip().lower()
    return default if not v else v in ("1", "on", "true", "yes")


def _warm() -> None:
    """Load the calculation model and the landing page's figures once, so the first visitor does not wait for them."""
    for name, fn in (("engine model", service._model), ("showcase", meta.showcase)):
        try:
            fn()
        except Exception:                          # warming up is a courtesy, never a failure
            log.warning("warm-up: %s could not be loaded", name, exc_info=True)


@asynccontextmanager
async def platform():
    """Start-up and shut-down of a running API (also used by api/hosted.py, which mounts this app):
    JSON logs, the database connection pools (db/connect.py, A-DEP-08) and a warm-up in the background.
    Pools and warm-up are off under pytest unless BHARATLCA_DB_POOL / BHARATLCA_WARM say on."""
    middleware.configure_logging()
    testing = "pytest" in sys.modules
    if _flag("BHARATLCA_DB_POOL", not testing):
        try:
            log.info("connection pools opened: %s", ", ".join(dbc.open_pools()) or "none")
        except dbc.PoolsUnavailable:
            log.warning("psycopg_pool is not installed: connecting per request")
    if _flag("BHARATLCA_WARM", not testing):
        threading.Thread(target=_warm, name="warm-up", daemon=True).start()
    try:
        yield
    finally:
        dbc.close_pools()


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    async with platform():
        yield

# Every route needs a session (a guest one is enough) except the short public list in auth.require_session
# (A-AUTH-07); routes that add data need an editor or admin (auth.Editor, closed to editors during read-only
# maintenance), routes that approve, publish or administer need an admin (auth.Admin) (A-AUTH-08, A-AUTH-13).
# The dependency sits on the app itself, so it covers every router below.
app = FastAPI(title="BharatLCA-Auto API", version=contract_version(), dependencies=[Depends(auth.require_session)],
              lifespan=_lifespan)
errors.install(app)                            # one error shape everywhere (api/errors.py)
# The web app signs in with a cookie, so CORS names the origins that may send it: BHARATLCA_ALLOWED_ORIGINS (comma
# separated) for a deployment on another address, and on this machine the web dev server (Vite, port 5173) and its
# preview (port 4173) only when BHARATLCA_DEV_CORS=on (docker-compose.yml for local development; off on the hosted
# site, where the web app shares the API's address). Not any port: every local port counts as the same site for the
# cookie, so another local app could otherwise act with the developer's session. Others go in ALLOWED_ORIGINS.
DEV_ORIGINS = r"https?://(localhost|127\.0\.0\.1):(5173|4173)"


def cors_options() -> dict:
    """CORSMiddleware settings from the environment (read once, when the app is made)."""
    origins = [o.strip() for o in os.environ.get("BHARATLCA_ALLOWED_ORIGINS", "").split(",") if o.strip()]
    return {"allow_origins": origins,
            "allow_origin_regex": DEV_ORIGINS if _flag("BHARATLCA_DEV_CORS", False) else None,
            "allow_credentials": True, "allow_methods": ["GET", "POST", "PUT", "PATCH", "DELETE"],
            "allow_headers": ["Content-Type", "Authorization", "X-Request-ID"],
            "expose_headers": ["X-Request-ID", "Retry-After", "Content-Disposition", "X-Total-Count"]}


CORS = cors_options()
# Middleware, inner to outer (each add_middleware wraps the ones before it; api/middleware.py has the full list).
# Guard and RateLimit sit inside CORS so that a 500 or a 429 still carries the CORS headers the browser needs.
app.add_middleware(middleware.Guard)
app.add_middleware(ratelimit.RateLimit)        # requests per visitor, the visitor's address behind a proxy
app.add_middleware(middleware.BodyLimit)       # 64 KB request bodies, except template uploads
app.add_middleware(middleware.HttpCache)       # ETag and Cache-Control on read-mostly answers
app.add_middleware(CORSMiddleware, **CORS)
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(middleware.RequestContext)  # request id, security headers, no-store default, access log
app.include_router(auth.router)                # /auth/...: sign in, guest, sign out; who may write (api/auth.py)
app.include_router(dbexplorer.router)          # /db/...: browse, search, query (read-only login; api/dbexplorer.py)
app.include_router(settings.router)            # /site/banner: the admin's banner, public (api/settings.py)
app.include_router(account.router)             # /me/...: personal settings, accounts only (api/account.py)
app.include_router(admin.router)               # /admin/...: users, sessions, settings, events, database (api/admin.py)
for _r in (meta, provenance, engine, quality, contribute, vault, review, exports):
    app.include_router(_r.router)
