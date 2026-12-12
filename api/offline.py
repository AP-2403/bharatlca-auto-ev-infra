"""Offline demo app (Round 1 PDF §6.1 Week 6: "build the offline Docker image"; §6.3: "Offline Docker build, cached
results"): the API under /api and the built dashboard (web/dist, built with VITE_API_BASE=/api) on one port, so the
demo needs no network and no separate web server.

    uvicorn api.offline:app --port 8080      -> http://localhost:8080 (dashboard), /api/docs (API)
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from api.main import app as api_app
from api.main import platform

WEB = Path(os.environ.get("BHARATLCA_WEB_DIST", Path(__file__).resolve().parents[1] / "web" / "dist")).resolve()


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    # A mounted app's own lifespan does not run, so the API's start-up (JSON logs, connection pools, warm-up) runs
    # here, as in api/hosted.py.
    async with platform():
        yield


app = FastAPI(title="BharatLCA-Auto (offline)", docs_url=None, redoc_url=None, openapi_url=None, lifespan=_lifespan)
app.mount("/api", api_app)


IMMUTABLE = "public, max-age=31536000, immutable"       # hashed files under /assets never change
REVALIDATE = "no-cache"                                  # index.html must always be checked, as in vercel.json


@app.get("/{path:path}", include_in_schema=False)
def web(path: str):
    """Static files of the built dashboard. A path without a file extension is a dashboard route (client-side
    router) and gets index.html; a missing file (a stale /assets/index-OLD.js, say) gets a plain 404, so the
    browser reports a missing file instead of a script that is really a web page."""
    if not (WEB / "index.html").is_file():
        raise HTTPException(503, "The dashboard is not built in this copy yet.")
    f = (WEB / path).resolve()
    if path and f.is_file() and f.is_relative_to(WEB):
        cache = IMMUTABLE if f.is_relative_to(WEB / "assets") else REVALIDATE
        return FileResponse(f, headers={"Cache-Control": cache})
    if path.startswith("assets/") or "." in path.rsplit("/", 1)[-1]:
        raise HTTPException(404, "That file is not here.")
    return FileResponse(WEB / "index.html", headers={"Cache-Control": REVALIDATE})
