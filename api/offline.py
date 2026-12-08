"""Offline demo app (Round 1 PDF §6.1 Week 6: "build the offline Docker image"; §6.3: "Offline Docker build, cached
results"): the API under /api and the built dashboard (web/dist, built with VITE_API_BASE=/api) on one port, so the
demo needs no network and no separate web server.

    uvicorn api.offline:app --port 8080      -> http://localhost:8080 (dashboard), /api/docs (API)
"""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from api.main import app as api_app

WEB = Path(os.environ.get("BHARATLCA_WEB_DIST", Path(__file__).resolve().parents[1] / "web" / "dist")).resolve()

app = FastAPI(title="BharatLCA-Auto (offline)", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/api", api_app)


@app.get("/{path:path}", include_in_schema=False)
def web(path: str):
    """Static files of the built dashboard; any other path is a dashboard route (client-side router)."""
    if not (WEB / "index.html").is_file():
        raise HTTPException(503, f"dashboard not built: no {WEB / 'index.html'}")
    f = (WEB / path).resolve()
    if path and f.is_file() and f.is_relative_to(WEB):
        return FileResponse(f)
    return FileResponse(WEB / "index.html")
