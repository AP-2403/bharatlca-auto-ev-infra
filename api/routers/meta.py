"""About the service and its data: health, the release record, the source register, documents, states and the
public landing page's showcase (A-AUTH-07: /health, /health/ready, /meta/release and /showcase answer without a
session; the rest need one, a guest one is enough)."""
from __future__ import annotations

import csv
import logging
import threading
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, JSONResponse

from api import admin, dbexplorer, errors, messages, service
from api.http import ts
from db import connect as dbc
from db.connect import connect
from integration.geo import STATES

router = APIRouter()
log = logging.getLogger("bharatlca.api")
ROOT = Path(__file__).resolve().parents[2]


@router.get("/health")
def health():
    """Liveness: the process answers. Touches nothing else (A-AUTH-07)."""
    return {"status": "ok"}


def _probe(kind: str) -> str:
    """'ok', 'down' or 'not_configured' for one database login, within about 2 seconds."""
    try:
        with dbc.probe(kind) as c, c.cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
            if kind == "writer":
                for check in admin._MIGRATION_MARKERS.values():
                    cur.execute(check)
                    if not cur.fetchone()[0]:
                        return "migrations_missing"
        return "ok"
    except dbc.NotConfigured:
        return "not_configured"
    except Exception:
        log.warning("readiness: the %s login cannot reach the database", kind, exc_info=True)
        return "down"


def _reader_functions() -> str:
    """'closed', 'open' (a managed database refused 005_reader_functions.sql's REVOKEs: see GET /admin/database) or
    'unknown'. Reported only; it does not make the service not ready."""
    try:
        with dbc.probe("writer") as c, c.cursor() as cur:
            found = admin.reader_open_functions(cur)
        return "unknown" if found is None else ("open" if found else "closed")
    except Exception:                                  # noqa: BLE001 - a report only, never a failure
        return "unknown"


@router.get("/health/ready")
def health_ready():
    """Readiness: the database answers to both logins and the migrations are applied. 200 or 503 (public)."""
    from api.main import app
    writer, reader = _probe("writer"), _probe("reader")
    out = {"status": "ready", "db": "ok" if writer in ("ok", "migrations_missing") else writer,
           "reader": reader, "migrations": "ok" if writer == "ok" else ("missing" if writer == "migrations_missing"
                                                                       else "unknown"),
           "engine_warm": service._model.cache_info().currsize > 0, "version": app.version,
           "pools": dbc.pool_stats(),
           "reader_functions": _reader_functions() if writer in ("ok", "migrations_missing") else "unknown"}
    if writer == "ok" and reader == "ok":
        return out
    part = ("the database" if out["db"] != "ok" else "the read-only login" if reader != "ok" else "the migrations")
    body = errors.envelope(503, f"The service is not ready: {part} is not available yet.", "not_ready")
    return JSONResponse({**out, **body, "status": "not_ready"}, status_code=503)


@router.get("/meta/release")
def release():
    """The latest release: version, git sha, data hash, DOI and its date (created_at, null when unknown)."""
    with connect() as c, c.cursor() as cur:
        cur.execute("SELECT version, git_sha, data_hash, doi, created_at FROM release ORDER BY created_at DESC LIMIT 1")
        r = cur.fetchone()
    from scripts.release_meta import load
    meta = load()                     # data/release.json: committed release record and its Zenodo DOI
    if not r:
        if meta:
            return {"version": meta["version"], "git_sha": meta.get("git_tag", ""), "data_hash": meta["data_hash"],
                    "doi": meta.get("doi"), "created_at": ts(meta.get("date"))}
        return {"version": "unreleased", "git_sha": "", "data_hash": "", "doi": None, "created_at": None}
    out = dict(zip(["version", "git_sha", "data_hash", "doi", "created_at"], r))
    out["created_at"] = ts(out["created_at"])
    if not out["doi"] and meta.get("version") == out["version"]:
        out["doi"] = meta.get("doi")
    return out


DOCS = {"methodology.md": "text/markdown", "validation_report.md": "text/markdown",
        "assumptions_register.md": "text/markdown", "assumptions_register.csv": "text/csv",
        "data_collection_framework.md": "text/markdown", "scalability_roadmap.md": "text/markdown",
        "cafe_cross_check.md": "text/markdown", "cs_c_body_materials.md": "text/markdown",
        "cs_e3w.md": "text/markdown", "n5_io_closure.md": "text/markdown", "ef31_indicators.md": "text/markdown",
        "demo_script.md": "text/markdown"}


@router.get("/sources")
def sources():
    """The source register (data/sources.csv, PDF Table 5), attributed on the About page."""
    with (ROOT / "data" / "sources.csv").open() as f:
        return [{k: r[k] for k in ("id", "title", "publisher", "layer", "tier", "licence", "url", "status")}
                | {"tier": int(r["tier"])} for r in csv.DictReader(f)]


@router.get("/files/{name}")
def doc_file(name: str):
    """Methodology, validation report and assumptions register (docs/)."""
    if name not in DOCS:
        raise HTTPException(404, messages.NO_DOCUMENT)
    return FileResponse(ROOT / "docs" / name, media_type=DOCS[name], filename=name)


@router.get("/states")
def states():
    return [{"code": k, "name": v} for k, v in sorted(STATES.items(), key=lambda kv: kv[1])]


# ---------------------------------------------------------------- the public landing page (A-AUTH-07)
SHOWCASE_TTL_S = 300
_showcase_lock = threading.Lock()
_showcase_cache: tuple[float, dict] | None = None


def _showcase_trace() -> dict | None:
    """The trace of one real, signed-off value: the provenance with the lowest id that has an approver, a quoted
    span and a page, and its exchange with the lowest id. Found through the read-only login, as the explorer does."""
    from api.routers.provenance import trace
    pv = dbexplorer.rows("provenance", limit=1, sort="id",
                         filter=["approver:notnull", "quoted_span:notnull", "page:notnull"])
    if not pv["rows"]:
        return None
    ex = dbexplorer.rows("exchange", limit=1, filter=[f"provenance_id:eq:{pv['rows'][0]['_pk']}"])
    return trace(int(ex["rows"][0]["_pk"])) if ex["rows"] else None


def _showcase_build() -> tuple[dict, bool]:
    """(the showcase, whether every part was read). A part that fails is null and the answer is not cached."""
    parts = {"tables": dbexplorer.tables, "sources": sources,
             "preview": lambda: dbexplorer.rows("process", limit=6, columns="id,name,tech_route,gapfill_level",
                                                sort="gapfill_level,id"),
             "trace": _showcase_trace}
    out, complete = {}, True
    for key, fn in parts.items():
        try:
            out[key] = fn()
        except Exception:                       # the landing page still shows the rest
            logging.getLogger("bharatlca.showcase").exception("showcase: %s could not be read", key)
            out[key], complete = None, False
    return out, complete


def clear_showcase() -> None:
    """Build the showcase afresh on its next visit (admin Maintenance; tests)."""
    global _showcase_cache
    _showcase_cache = None


@router.get("/showcase")
def showcase():
    """What the public landing page shows, in one answer: the table list with row counts (as GET /db/tables), the
    source register (GET /sources), six processes (GET /db/tables/process/rows?limit=6&columns=id,name,tech_route,
    gapfill_level&sort=gapfill_level,id) and one signed-off value traced to its source (GET /provenance/exchange/
    {id}, or null). Kept for SHOWCASE_TTL_S seconds in memory; nothing else is readable without a session."""
    global _showcase_cache
    with _showcase_lock:
        hit = _showcase_cache
        if hit and time.monotonic() - hit[0] < SHOWCASE_TTL_S:
            return hit[1]
        out, complete = _showcase_build()
        if complete:
            _showcase_cache = (time.monotonic(), out)
            return out
    # a part could not be read just now: answer with what there is, and tell browsers and shared caches not to keep it
    return JSONResponse(out, headers={"Cache-Control": "no-store"})
