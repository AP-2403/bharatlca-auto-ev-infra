"""FastAPI service implementing contracts/api/openapi.yaml.

Day 1: health, release, states, provenance trace and quality summary read the real DB.
Other contract endpoints return 501 until their workstream lands them (see
IMPLEMENTATION_PLAN.md §7). WS-3 builds the dashboard against the contract, with mocks
for 501 routes.
"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from db.connect import connect
from integration.geo import STATES

app = FastAPI(title="BharatLCA-Auto API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/meta/release")
def release():
    with connect() as c, c.cursor() as cur:
        cur.execute("SELECT version, git_sha, data_hash, doi, created_at FROM release ORDER BY created_at DESC LIMIT 1")
        r = cur.fetchone()
    if not r:
        return {"version": "unreleased", "git_sha": "", "data_hash": "", "doi": None}
    return dict(zip(["version", "git_sha", "data_hash", "doi", "created_at"], r))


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


def _todo(name: str):
    def handler():
        raise HTTPException(501, f"{name}: not implemented yet (see IMPLEMENTATION_PLAN.md §7)")
    return handler


for _path, _method in [
    ("/vehicles", "get"), ("/vehicles/{vehicle_id}", "get"), ("/assess", "post"), ("/compare", "post"),
    ("/grid/factors", "get"), ("/map", "post"), ("/quality/gaps", "get"), ("/contribute", "post"),
    ("/contribute/{submission_id}", "get"), ("/review/queue", "get"), ("/review/{item_id}/decision", "post"),
    ("/insights", "post"), ("/export/openlca", "get"),
]:
    app.add_api_route(_path, _todo(_path), methods=[_method.upper()], include_in_schema=False)
