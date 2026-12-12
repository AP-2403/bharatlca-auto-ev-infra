"""FastAPI service implementing contracts/api/openapi.yaml.

Day 1: health, release, states, provenance trace and quality summary read the real DB.
Vehicles, assess, compare and grid factors run the engine (api/service.py; Monte Carlo summaries,
n_runs = 1000 by default, PDF §4.4). Contribute, the supplier vault, the N3 review queue and the exports write
through ingestion/ and curation/. Every contract endpoint is implemented.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from typing import Annotated

from fastapi import Body, Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from api import auth, dbexplorer, ratelimit, service
from db.connect import connect
from integration.geo import STATES

# Every route needs a session (a guest one is enough) except the short public list in auth.require_session
# (A-AUTH-07); routes that write also need an admin (auth.Admin).
app = FastAPI(title="BharatLCA-Auto API", version="1.0.0", dependencies=[Depends(auth.require_session)])
# The web app signs in with a cookie, so CORS names the origins that may send it: this machine on any port, plus
# BHARATLCA_ALLOWED_ORIGINS (comma separated) for a deployment on another address.
_ORIGINS = [o.strip() for o in os.environ.get("BHARATLCA_ALLOWED_ORIGINS", "").split(",") if o.strip()]
# Requests per visitor and the visitor's address behind a proxy (api/ratelimit.py). Added before CORS so that CORS
# is the outer layer and a 429 answer still carries the CORS headers the browser needs to read it.
app.add_middleware(ratelimit.RateLimit)
app.add_middleware(CORSMiddleware, allow_origins=_ORIGINS,
                   allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.include_router(auth.router)                # /auth/...: sign in, guest, sign out; who may write (api/auth.py)
app.include_router(dbexplorer.router)          # /db/...: browse, search, query (read-only login; api/dbexplorer.py)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/meta/release")
def release():
    with connect() as c, c.cursor() as cur:
        cur.execute("SELECT version, git_sha, data_hash, doi, created_at FROM release ORDER BY created_at DESC LIMIT 1")
        r = cur.fetchone()
    from scripts.release_meta import load
    meta = load()                     # data/release.json: committed release record and its Zenodo DOI
    if not r:
        if meta:
            return {"version": meta["version"], "git_sha": meta.get("git_tag", ""), "data_hash": meta["data_hash"],
                    "doi": meta.get("doi"), "created_at": meta.get("date")}
        return {"version": "unreleased", "git_sha": "", "data_hash": "", "doi": None}
    out = dict(zip(["version", "git_sha", "data_hash", "doi", "created_at"], r))
    if not out["doi"] and meta.get("version") == out["version"]:
        out["doi"] = meta.get("doi")
    return out


DOCS = {"methodology.md": "text/markdown", "validation_report.md": "text/markdown",
        "assumptions_register.md": "text/markdown", "assumptions_register.csv": "text/csv",
        "data_collection_framework.md": "text/markdown", "scalability_roadmap.md": "text/markdown",
        "cafe_cross_check.md": "text/markdown", "cs_c_body_materials.md": "text/markdown",
        "cs_e3w.md": "text/markdown", "n5_io_closure.md": "text/markdown", "ef31_indicators.md": "text/markdown", "demo_script.md": "text/markdown"}


@app.get("/sources")
def sources():
    """The source register (data/sources.csv, PDF Table 5), attributed on the About page."""
    import csv
    from pathlib import Path
    with (Path(__file__).resolve().parents[1] / "data" / "sources.csv").open() as f:
        return [{k: r[k] for k in ("id", "title", "publisher", "layer", "tier", "licence", "url", "status")}
                | {"tier": int(r["tier"])} for r in csv.DictReader(f)]


@app.get("/files/{name}")
def doc_file(name: str):
    """Methodology, validation report and assumptions register (docs/)."""
    from pathlib import Path

    from fastapi.responses import FileResponse
    if name not in DOCS:
        raise HTTPException(404, f"no document {name!r}")
    return FileResponse(Path(__file__).resolve().parents[1] / "docs" / name, media_type=DOCS[name], filename=name)


@app.get("/states")
def states():
    return [{"code": k, "name": v} for k, v in sorted(STATES.items(), key=lambda kv: kv[1])]


@app.get("/provenance/exchange/{exchange_id}")
def trace(exchange_id: int):
    with connect() as c, c.cursor() as cur:
        cur.execute(
            """SELECT e.id, e.amount, f.unit, e.gsd,
                      e.dqi_reliability, e.dqi_completeness, e.dqi_temporal, e.dqi_geographic, e.dqi_technological,
                      p.id, p.name, p.state_code, p.year, p.is_synthetic, p.gapfill_level,
                      f.id, f.name,
                      s.id, s.title, s.publisher, s.url, s.tier,
                      pv.doc_sha256, pv.page, pv.table_ref, pv.quoted_span, pv.extractor, pv.extractor_version,
                      pv.approver, pv.approved_at
               FROM exchange e
               JOIN process p ON p.id = e.process_id
               JOIN flow f ON f.id = e.flow_id
               JOIN provenance pv ON pv.id = e.provenance_id
               JOIN source s ON s.id = pv.source_id
               WHERE e.id = %s""", (exchange_id,))
        r = cur.fetchone()
        if not r:
            raise HTTPException(404, "exchange not found")
        cur.execute(
            """SELECT pv.source_id, c.amount, c.dqi_mean, c.selected FROM exchange_candidate c
               JOIN provenance pv ON pv.id = c.provenance_id WHERE c.exchange_id = %s""", (exchange_id,))
        cands = [dict(zip(["source_id", "amount", "dqi_mean", "selected"], x)) for x in cur.fetchall()]
    return {
        "exchange_id": r[0], "amount": r[1], "unit": r[2], "gsd": r[3],
        "pedigree": dict(zip(["reliability", "completeness", "temporal", "geographic", "technological"], r[4:9])),
        "process": dict(zip(["id", "name", "state_code", "year", "synthetic", "gapfill_level"], r[9:15])),
        "flow": {"id": r[15], "name": r[16]},
        "provenance": {
            "source": dict(zip(["id", "title", "publisher", "url", "tier"], r[17:22])),
            **dict(zip(["doc_sha256", "page", "table_ref", "quoted_span", "extractor", "extractor_version",
                        "approver", "approved_at"], r[22:30])),
        },
        "candidates": cands,
    }


# ---------------------------------------------------------------- the public landing page (A-AUTH-07)
SHOWCASE_TTL_S = 300
_showcase_lock = threading.Lock()
_showcase_cache: tuple[float, dict] | None = None


def _showcase_trace() -> dict | None:
    """The trace of one real, signed-off value: the provenance with the lowest id that has an approver, a quoted
    span and a page, and its exchange with the lowest id. Found through the read-only login, as the explorer does."""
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
    """For tests."""
    global _showcase_cache
    _showcase_cache = None


@app.get("/showcase")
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


@app.get("/provenance/processes")
def provenance_processes(q: str = "", source: str | None = None, limit: int = 50):
    """Processes in the data store whose id or name contains q (case-insensitive), for the Provenance page."""
    with connect() as c, c.cursor() as cur:
        cur.execute("""SELECT p.id, p.name, p.state_code, p.year, p.is_synthetic, p.gapfill_level, p.status,
                              count(e.id),
                              avg((e.dqi_reliability + e.dqi_completeness + e.dqi_temporal + e.dqi_geographic
                                   + e.dqi_technological) / 5.0)
                       FROM process p LEFT JOIN exchange e ON e.process_id = p.id
                       WHERE (p.id ILIKE %s OR p.name ILIKE %s)
                         AND (%s::text IS NULL OR EXISTS (SELECT 1 FROM exchange e2 JOIN provenance pv2
                              ON pv2.id = e2.provenance_id WHERE e2.process_id = p.id AND pv2.source_id = %s))
                       GROUP BY p.id ORDER BY p.name LIMIT %s""",
                    (f"%{q}%", f"%{q}%", source, source, max(1, min(limit, 500))))
        rows = cur.fetchall()
    return [{"id": r[0], "name": r[1], "state_code": r[2], "year": r[3], "synthetic": r[4], "gapfill_level": r[5],
             "status": r[6], "n_exchanges": r[7], "dqi_mean": float(r[8]) if r[8] is not None else None} for r in rows]


@app.get("/provenance/process/{process_id}")
def provenance_process(process_id: str):
    """One process with every exchange, its source and pedigree (one click further: /provenance/exchange/{id})."""
    with connect() as c, c.cursor() as cur:
        cur.execute("""SELECT id, name, state_code, year, tech_route, is_synthetic, gapfill_level, status,
                              reference_flow, reference_amount FROM process WHERE id = %s""", (process_id,))
        p = cur.fetchone()
        if not p:
            raise HTTPException(404, f"process {process_id!r} not found")
        cur.execute("""SELECT e.id, e.direction, f.id, f.name, f.kind, e.amount, f.unit, e.provider_process_id,
                              (e.dqi_reliability + e.dqi_completeness + e.dqi_temporal + e.dqi_geographic
                               + e.dqi_technological) / 5.0, e.gsd, pv.source_id, pv.page, pv.approver
                       FROM exchange e JOIN flow f ON f.id = e.flow_id JOIN provenance pv ON pv.id = e.provenance_id
                       WHERE e.process_id = %s ORDER BY e.direction, f.kind DESC, f.name""", (process_id,))
        ex = cur.fetchall()
    keys = ["id", "name", "state_code", "year", "tech_route", "synthetic", "gapfill_level", "status",
            "reference_flow", "reference_amount"]
    return dict(zip(keys, p)) | {"exchanges": [
        {"exchange_id": r[0], "direction": r[1], "flow_id": r[2], "flow_name": r[3], "kind": r[4], "amount": r[5],
         "unit": r[6], "provider_process_id": r[7], "dqi_mean": float(r[8]), "gsd": r[9], "source_id": r[10],
         "page": r[11], "approver": r[12]} for r in ex]}


@app.get("/provenance/signoff")
def signoff_status():
    """Human approval of every value (PDF §3): per source, how many provenance records a reviewer has signed off."""
    with connect() as c, c.cursor() as cur:
        cur.execute("""SELECT s.id, s.title, s.publisher, s.tier, count(pv.id), count(pv.approver),
                              string_agg(DISTINCT pv.approver, ', ')
                       FROM source s JOIN provenance pv ON pv.source_id = s.id
                       GROUP BY s.id ORDER BY count(pv.id) - count(pv.approver) DESC, s.id""")
        rows = cur.fetchall()
    from ingestion import provenance_check
    chk = provenance_check.load()
    out = []
    for r in rows:
        c = chk["sources"].get(r[0])
        out.append({"source_id": r[0], "title": r[1], "publisher": r[2], "tier": r[3], "n_values": r[4],
                    "n_approved": r[5], "approvers": r[6],
                    "auto_check": None if c is None else {
                        "records": c["records"], "passed": c["passed"], "page_checked": c["page_checked"],
                        "checked_at": chk["checked_at"],
                        "flags": [{"provenance_id": f["provenance_id"], "page": f["page"], "issues": f["issues"]}
                                  for f in c["flags"]]}})
    return out


@app.post("/provenance/signoff")
def signoff(body: Annotated[dict, Body()], _admin: auth.Admin):
    """Reviewer signs off every not-yet-approved value of one source after checking them on this page.
    The reviewer is the signed-in admin (A-C-03); a 'reviewer' in the body is ignored."""
    from psycopg.types.json import Jsonb
    sid, reviewer = body.get("source_id"), _who(_admin)
    if not sid or not isinstance(sid, str):
        raise HTTPException(422, "source_id is required")
    with connect() as c, c.transaction(), c.cursor() as cur:
        cur.execute("SELECT 1 FROM source WHERE id = %s", (sid,))
        if not cur.fetchone():
            raise HTTPException(404, f"source {sid!r} not found")
        cur.execute("""SELECT 1 FROM exchange x JOIN process p ON p.id = x.process_id
                       JOIN provenance pv ON pv.id = x.provenance_id WHERE pv.source_id = %s AND p.is_synthetic
                       LIMIT 1""", (sid,))
        if cur.fetchone():
            raise HTTPException(409, f"{sid} is synthetic: synthetic values are never approved (A-PV-02)")
        cur.execute("""UPDATE provenance SET approver = %s, approved_at = now()
                       WHERE source_id = %s AND approver IS NULL RETURNING approved_at""", (reviewer, sid))
        stamped = cur.fetchall()
        n = len(stamped)
        if n:                                        # kept with the data, re-applied on rebuild (ingestion/signoffs.py)
            from ingestion import signoffs
            from ingestion.provenance_check import fingerprint
            signoffs.record({"source_id": sid, "reviewer": reviewer, "approved_at": stamped[0][0].isoformat(),
                             "values_approved": n, "fingerprint": fingerprint(cur, sid),
                             "note": body.get("note") or ""})
        cur.execute("""INSERT INTO audit_log (actor, action, object_type, object_id, after)
                       VALUES (%s, 'signoff_source', 'source', %s, %s)""",
                    (reviewer, sid, Jsonb({"values_approved": n, "note": body.get("note")})))
    return {"source_id": sid, "reviewer": reviewer, "values_approved": n}


@app.get("/quality/summary")
def quality_summary():
    with connect() as c, c.cursor() as cur:
        cur.execute("SELECT count(*), count(*) FILTER (WHERE is_synthetic) FROM process")
        n_proc, n_syn = cur.fetchone()
        cur.execute("""SELECT round((dqi_reliability + dqi_completeness + dqi_temporal + dqi_geographic
                                     + dqi_technological) / 5.0)::int AS d, count(*) FROM exchange GROUP BY d""")
        hist = {str(d): n for d, n in cur.fetchall()}
        cur.execute("SELECT count(*) FROM exchange")
        n_ex = cur.fetchone()[0]
        cur.execute("""SELECT s.tier, count(*) FROM exchange e JOIN provenance pv ON pv.id = e.provenance_id
                       JOIN source s ON s.id = pv.source_id GROUP BY s.tier""")
        tiers = {str(t): n for t, n in cur.fetchall()}
        cur.execute("SELECT gapfill_level, count(*) FROM process GROUP BY gapfill_level")
        gap = {str(g): n for g, n in cur.fetchall()}
    return {"n_processes": n_proc, "n_exchanges": n_ex, "dqi_histogram": hist, "by_tier": tiers,
            "by_gapfill_level": gap, "synthetic_count": n_syn}


def _call(fn, *a, **k):
    """Engine errors -> contract responses: unknown id 404, invalid input 422, model not built yet 501."""
    try:
        return fn(*a, **k)
    except service.NotFound as e:
        raise HTTPException(404, str(e.args[0])) from e
    except NotImplementedError as e:
        raise HTTPException(501, str(e)) from e
    except (KeyError, ValueError, TypeError) as e:
        raise HTTPException(422, str(e.args[0]) if e.args else repr(e)) from e


@app.get("/vehicles")
def vehicles(case: str = "CS-A"):
    return _call(service.vehicles, case)


@app.get("/vehicles/{vehicle_id}")
def vehicle(vehicle_id: str):
    return _call(service.vehicle, vehicle_id)


@app.post("/assess")
def assess(body: Annotated[dict, Body()]):
    if body.get("bom_overrides"):
        raise HTTPException(501, "bom_overrides: build-your-own vehicle is not implemented yet")
    if "vehicle_id" not in body or not isinstance(body.get("scenario"), dict):
        raise HTTPException(422, "vehicle_id and scenario are required")
    return _call(service.assess, body["vehicle_id"], body["scenario"], None, body.get("uncertainty", True),
                 body.get("n_runs", 1000))


@app.post("/compare")
def compare(body: Annotated[dict, Body()]):
    alts = body.get("alternatives")
    if not isinstance(alts, list) or not all(isinstance(a, dict) and {"label", "vehicle_id", "scenario"} <= a.keys()
                                             for a in alts):
        raise HTTPException(422, "alternatives: list of {label, vehicle_id, scenario} required")
    return _call(service.compare, alts, body.get("grid_scenarios"), body.get("n_runs", 1000), body.get("seed", 42))


@app.get("/grid/factors")
def grid_factors(state: str | None = None, year_from: int | None = None, year_to: int | None = None,
                 scenario: str = "planned", basis: str = "consumption"):
    return _call(service.grid_factors, state, year_from, year_to, scenario, basis)


@app.post("/map")
def map_(body: Annotated[dict, Body()]):
    if "metric" not in body or "year" not in body:
        raise HTTPException(422, "metric and year are required")
    return _call(service.map_values, body["metric"], int(body["year"]), body.get("alt_vehicle_id"),
                 body.get("bev_vehicle_id"), body.get("scenario"), body.get("n_runs", 1000), body.get("seed", 42))


@app.post("/insights")
def insights(body: Annotated[dict, Body()]):
    alts = body.get("alternatives")
    if not isinstance(alts, list) or not all(isinstance(a, dict) and {"label", "vehicle_id", "scenario"} <= a.keys()
                                             for a in alts):
        raise HTTPException(422, "alternatives: list of {label, vehicle_id, scenario} required")
    return _call(service.insights, alts, body.get("grid_scenarios"), body.get("n_runs", 1000), body.get("seed", 42))


@app.post("/battery")
def battery_(body: Annotated[dict, Body()]):
    return _call(service.battery_cases, body.get("chemistries"), body.get("cell_origins"), body.get("eol_options"),
                 body.get("eol_mode", "cff"), body.get("grid_scenario", "planned"), body.get("second_life_displacement"),
                 body.get("n_runs", 1000), body.get("seed", 42))


@app.get("/quality/gaps")
def quality_gaps(case_study: str = "CS-A", top: int = 10):
    return _call(service.gaps, case_study, top)


@app.get("/quality/gaps.csv")
def quality_gaps_csv(case_study: str = "CS-A", top: int = 10):
    """N4 for ICAT: the ranked data-collection list as a spreadsheet (Eq. 2 with what to collect and where)."""
    import csv
    import io

    from fastapi.responses import Response
    rows = _call(service.gaps, case_study, top)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["rank", "parameter", "priority", "sobol_total", "mean_pedigree", "cost_class", "what_to_collect"])
    for r in rows:
        w.writerow([r["rank"], r["parameter"], f"{r['priority']:.4f}", f"{r['sobol_total']:.4f}", f"{r['dqi']:.2f}",
                    r["cost_class"], r.get("suggested_source", "")])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="data_gaps_{case_study}.csv"'})


@app.get("/vehicles/{vehicle_id}/components")
def vehicle_components(vehicle_id: str, reference_year: int = 2026):
    """Supplier footprint summaries: cradle-to-gate kg CO2e per component (exports/pcf.py)."""
    from exports import pcf
    return _call(pcf.components, vehicle_id, reference_year)


@app.get("/export/pcf/{vehicle_id}")
def export_pcf(vehicle_id: str, component: str | None = None, reference_year: int = 2026):
    """N9: PCF summary of a vehicle (cradle to factory gate) or one component (cradle to gate)."""
    from fastapi.responses import JSONResponse

    from exports import pcf
    out = _call(pcf.pcf, vehicle_id, component, reference_year)
    name = f"pcf_{vehicle_id}{'_' + component if component else ''}.json"
    return JSONResponse(out, headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ---------------------------------------------------------------- Contribute: five steps (PDF §5)
def _who(admin: dict) -> str:
    """The signed-in admin as recorded on a submission, decision, release or sign-off: a public label, display name
    and account number, never the sign-in email (A-C-03). These records are readable by any session, guest included."""
    from ingestion.contribute import account_label
    if not isinstance(admin.get("id"), int) or isinstance(admin.get("id"), bool):
        raise HTTPException(403, "this account cannot be recorded as a reviewer; sign in with an admin account")
    return account_label(admin.get("name"), admin["id"])


def _admin_or_none(request: Request) -> dict | None:
    """The signed-in admin, or None for anyone else: read routes that also have a public view (A-C-09)."""
    who = auth.current(request)
    return who if who and who.get("role") == "admin" else None


MaybeAdmin = Annotated[dict | None, Depends(_admin_or_none)]


def _contrib(fn, *a, **k):
    from ingestion import contribute as ct
    try:
        with connect() as c:
            return fn(c, *a, **k)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except (ct.ContributeError, ValueError, KeyError) as e:
        raise HTTPException(422, str(e)) from e


async def _template_body(request: Request) -> tuple[str, dict]:
    """{kind, payload} from a JSON body of at most MAX_PAYLOAD_BYTES (A-C-04), read before it is parsed."""
    import json

    from ingestion import contribute as ct
    limit = ct.MAX_PAYLOAD_BYTES
    size = request.headers.get("content-length", "")
    if size.isdigit() and int(size) > limit:
        raise HTTPException(413, f"the template is larger than {limit // 1_000_000} MB")
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > limit:
            raise HTTPException(413, f"the template is larger than {limit // 1_000_000} MB")
    try:
        body = json.loads(buf)
    except ValueError as e:
        raise HTTPException(422, "the request body is not JSON") from e
    if not isinstance(body, dict):
        raise HTTPException(422, "send {kind, payload}")
    kind, payload = body.get("kind"), body.get("payload")
    if kind not in ct.KINDS:
        raise HTTPException(422, f"kind must be one of {', '.join(ct.KINDS)}")
    if not isinstance(payload, dict):
        raise HTTPException(422, "payload must be a template object")
    return kind, payload


async def _template_file(request: Request, who: str) -> tuple[str, dict]:
    """{kind, file} from a multipart form: a filled .xlsx or .json template of at most MAX_UPLOAD_BYTES (A-C-04)."""
    from starlette.datastructures import UploadFile as FormFile

    from ingestion import contribute as ct
    limit = ct.MAX_UPLOAD_BYTES
    size = request.headers.get("content-length", "")
    if not size.isdigit():          # the server reads no more than the declared length, so the limit below holds
        raise HTTPException(411, "send the file with its size (a Content-Length header)")
    if int(size) > limit + 64_000:                                    # the file plus the form's own few lines
        raise HTTPException(413, f"the file is larger than {limit // 1_000_000} MB")
    form = await request.form(max_files=1, max_fields=4)
    kind, file = form.get("kind"), form.get("file")
    if kind not in ct.KINDS:
        raise HTTPException(422, f"kind must be one of {', '.join(ct.KINDS)}")
    if not isinstance(file, FormFile):
        raise HTTPException(422, "attach the filled template (.xlsx or .json)")
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"the file is larger than {limit // 1_000_000} MB")
    try:
        return kind, ct.read_template(kind, file.filename or "", data, who)
    except (ct.ContributeError, ValueError, KeyError) as e:
        raise HTTPException(422, f"could not read the template: {e}") from e


@app.get("/templates/{kind}")
def template_file(kind: str):
    """Step 1: the blank Excel template (contracts/templates/*.xlsx, generated from the frozen JSON Schemas)."""
    from pathlib import Path

    from fastapi.responses import FileResponse
    if kind not in ("process", "bom", "grid"):
        raise HTTPException(404, f"no template {kind!r}")
    p = Path(__file__).resolve().parents[1] / "contracts" / "templates" / f"{kind}_template.xlsx"
    return FileResponse(p, filename=p.name,
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.post("/contribute", status_code=201)
async def contribute(request: Request, _admin: auth.Admin):
    """Steps 1-3 from a filled template file (multipart {kind, file}). The submitter is the signed-in admin
    (A-C-03). The form is read here, after the admin check, never before it, and within the size limit (A-C-04)."""
    from fastapi.concurrency import run_in_threadpool

    from ingestion import contribute as ct
    who = _who(_admin)
    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        raise HTTPException(422, "attach the filled template (.xlsx or .json) as a form upload")
    kind, payload = await _template_file(request, who)
    return await run_in_threadpool(_contrib, ct.submit, kind, payload, who)


@app.get("/contribute/options")
def contribute_options():
    """What the Add data form offers: allowed licences, the templates' fixed choices (read from the JSON Schemas),
    gap-filling levels, plausibility ranges and size limits. Nothing here is a second copy of a rule."""
    import json
    from pathlib import Path

    from ingestion import contribute as ct
    from integration.gapfill import LEVELS
    from integration.validate import LAB_ENERGY_RANGES, MASS_BALANCE_TOL
    from scripts.check_sources import ALLOWED
    d = Path(__file__).resolve().parents[1] / "contracts" / "templates"
    proc = json.loads((d / "process.schema.json").read_text())["$defs"]
    bom = json.loads((d / "bom.schema.json").read_text())["properties"]
    grid = json.loads((d / "grid.schema.json").read_text())["properties"]
    v, line = bom["vehicle"]["properties"], bom["bom"]["items"]["properties"]
    sy, ch = grid["state_year"]["items"]["properties"], grid["charging_profile"]["items"]["properties"]
    return {
        "kinds": list(ct.KINDS), "licences": sorted(ALLOWED), "tiers": proc["source"]["properties"]["tier"]["enum"],
        "flow_kinds": proc["flow"]["properties"]["kind"]["enum"],
        "gapfill_levels": [{"level": k, "label": lab} for k, lab in sorted(LEVELS.items())],
        "bom": {"segments": v["segment"]["enum"], "powertrains": v["powertrain"]["enum"],
                "lab_energy_units": v["lab_energy_unit"]["enum"], "lab_cycles": v["lab_cycle"]["enum"],
                "components": line["component"]["enum"], "origins": line["origin"]["enum"],
                "mass_balance_tolerance": MASS_BALANCE_TOL,
                "lab_energy_ranges": [{"powertrain": p, "unit": u, "min": lo, "max": hi}
                                      for (p, u), (lo, hi) in LAB_ENERGY_RANGES.items()]},
        "grid": {"scenarios": sy["scenario"]["enum"], "charging_profiles": ch["profile"]["enum"],
                 "year_min": sy["year"]["minimum"], "year_max": sy["year"]["maximum"]},
        "max_payload_bytes": ct.MAX_PAYLOAD_BYTES, "max_upload_bytes": ct.MAX_UPLOAD_BYTES,
    }


@app.post("/contribute/check")
async def contribute_check(request: Request, _admin: auth.Admin):
    """Steps 2-3 without saving (A-C-05): the checks and proposed data-quality score of a template, sent as JSON
    {kind, payload} or as a filled file (multipart {kind, file}). The answer includes the payload as checked."""
    from fastapi.concurrency import run_in_threadpool

    from ingestion import contribute as ct
    who = _who(_admin)
    if request.headers.get("content-type", "").startswith("multipart/form-data"):
        kind, payload = await _template_file(request, who)
    else:
        kind, payload = await _template_body(request)
    return await run_in_threadpool(_contrib, ct.check, kind, payload, who)


@app.post("/contribute/json", status_code=201)
async def contribute_json(request: Request, _admin: auth.Admin):
    """Steps 1-3 from a template sent as JSON {kind, payload}, as the Add data form builds it (same as an upload)."""
    from fastapi.concurrency import run_in_threadpool

    from ingestion import contribute as ct
    who = _who(_admin)
    kind, payload = await _template_body(request)
    return await run_in_threadpool(_contrib, ct.submit, kind, payload, who)


@app.get("/contribute")
def contributions(viewer: MaybeAdmin, status: str | None = None):
    """Submissions, newest first: all of them for an admin, approved and released ones for anyone else (A-C-09)."""
    from ingestion import contribute as ct
    return _contrib(ct.list_submissions, status, viewer is None)


@app.get("/contribute/{submission_id}")
def contribution(submission_id: int, viewer: MaybeAdmin):
    """One submission; one not yet approved (or rejected) is found by admins only (A-C-09)."""
    from ingestion import contribute as ct
    return _contrib(ct.get, submission_id, False, viewer is None)


@app.get("/contribute/{submission_id}/payload")
def contribution_payload(submission_id: int, _admin: auth.Admin):
    """One submission with the template itself, for the admins who review it: a dataset is public once a reviewer
    has approved it (A-DB-02), and the review screen has to show it before that."""
    from ingestion import contribute as ct
    return _contrib(ct.get, submission_id, True)


@app.post("/contribute/{submission_id}/decision")
def contribution_decision(submission_id: int, body: Annotated[dict, Body()], _admin: auth.Admin):
    """Step 4. The reviewer is the signed-in admin and must be another account than the submitter (A-C-02, A-C-03)."""
    from ingestion import contribute as ct
    if body.get("decision") not in ("approve", "reject"):
        raise HTTPException(422, "decision must be 'approve' or 'reject'")
    dq = body.get("dq_score")
    if dq is not None and (isinstance(dq, bool) or not isinstance(dq, int | float)):
        raise HTTPException(422, "dq_score must be a number from 1 to 5")
    note = body.get("note")
    if note is not None and not isinstance(note, str):
        raise HTTPException(422, "note must be text")
    return _contrib(ct.decide, submission_id, _who(_admin), body["decision"] == "approve", dq, note or None)


@app.get("/releases")
def releases():
    from ingestion import contribute as ct
    return _contrib(ct.list_releases)


@app.post("/releases", status_code=201)
def make_release(body: Annotated[dict, Body()], _admin: auth.Admin):
    """Step 5. Recorded as published by the signed-in admin (A-C-03)."""
    from ingestion import contribute as ct
    version, notes = body.get("version") or None, body.get("notes") or None
    if not all(x is None or isinstance(x, str) for x in (version, notes)):
        raise HTTPException(422, "version and notes must be text")
    return _contrib(ct.release, _who(_admin), version, notes)


# ---------------------------------------------------------------- N8 confidential supplier vault
def _vault(fn, *a):
    from ingestion import vault
    try:
        with connect() as c:
            return fn(c, *a)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except vault.VaultError as e:
        raise HTTPException(422, str(e)) from e


@app.post("/vault/entries", status_code=201)
def vault_submit(body: dict, _admin: auth.Admin):
    """Store one confidential supplier value; only a receipt comes back. No route returns individual entries."""
    from ingestion import vault
    keys = ("contributor", "product", "product_unit", "metric", "value", "year")
    if missing := [k for k in keys if k not in body]:
        raise HTTPException(422, f"missing {missing}")
    return _vault(vault.submit, *(body[k] for k in keys))


@app.get("/vault/aggregates")
def vault_aggregates():
    """Aggregates per product, metric and year; values only where >= 5 contributors and no dominant one."""
    from ingestion import vault
    return _vault(vault.aggregates)


@app.post("/vault/aggregates/contribute", status_code=201)
def vault_to_contribute(body: dict, _admin: auth.Admin):
    """Send one publishable aggregate into the five-step Contribute flow as a process template, submitted by the
    signed-in admin (A-C-03)."""
    from ingestion import contribute as ct
    from ingestion import vault
    who = _who(_admin)
    if not body.get("key") or not isinstance(body["key"], str):
        raise HTTPException(422, "key is required")
    payload = _vault(vault.to_template, body["key"])
    return _contrib(ct.submit, "process", payload, who)


# ---------------------------------------------------------------- N3 review queue (PDF Fig. 2 "Approve")
def _review(fn, *a):
    from curation import queue
    try:
        with connect() as c:
            return fn(c, *a)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except queue.ReviewError as e:
        raise HTTPException(422, str(e)) from e


@app.get("/review/queue")
def review_queue(status: str = "pending"):
    """AI-extracted values with their checks; status pending / approved / rejected / re_extract / all."""
    from curation import queue
    if status != "all" and status not in ("pending", *queue.STATUS.values()):
        raise HTTPException(422, f"unknown status {status!r}")
    return _review(queue.queue, None if status == "all" else status)


@app.post("/review/{item_id}/decision")
def review_decision(item_id: int, body: dict, _admin: auth.Admin):
    """Human sign-off: approve (pedigree required; not on a failed check; a flag needs a note), reject, re_extract.
    The reviewer is the signed-in admin (A-C-03)."""
    from curation import queue
    who = _who(_admin)
    if not body.get("decision"):
        raise HTTPException(422, "decision is required")
    return _review(queue.decide, item_id, who, body["decision"], body.get("pedigree"), body.get("note"))


@app.get("/review/runs")
def review_runs():
    """Recorded extraction runs (curation/runs): what was sent, every check, the values abstained on."""
    from curation import pipeline
    return pipeline.runs()


@app.get("/review/runs/{run_id}/replay")
def review_replay(run_id: str):
    """Replay a recorded run: the same recorded outputs, checks re-run now (no PDF, no API key, no model call)."""
    import json

    from curation import pipeline
    path = pipeline.RUNS / f"{run_id}.json"
    if "/" in run_id or ".." in run_id or not path.exists():
        raise HTTPException(404, f"no recorded run {run_id!r}")
    rec = pipeline.replay(json.loads(path.read_text()))
    return {"run_id": run_id, "log": pipeline.log_lines(rec), "summary": rec["summary"]}


@app.get("/review/ready")
def review_ready():
    """Company-years whose approved values are enough for a process template (A-N3-08)."""
    from curation import queue
    return _review(queue.ready)


@app.post("/review/contribute", status_code=201)
def review_to_contribute(body: dict, _admin: auth.Admin):
    """Approved values of one company-year -> process template -> the five Contribute steps."""
    from curation import queue
    from ingestion import contribute as ct
    who = _who(_admin)
    if not body.get("entity") or not body.get("period"):
        raise HTTPException(422, "entity and period are required")
    payload = _review(queue.to_template, body["entity"], body["period"])
    return _contrib(ct.submit, "process", payload, who)


@app.get("/export/openlca")
def export_openlca():
    """openLCA JSON-LD zip of the current release (exports/openlca.py)."""
    from fastapi.responses import Response

    from exports import openlca
    return Response(openlca.export_zip(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="bharatlca-auto-openlca.zip"'})
