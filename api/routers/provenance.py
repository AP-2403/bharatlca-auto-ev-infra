"""Where every value comes from: the trace of one value to its source, processes with their values, and the
sign-off of sources by a reviewer (PDF §3: human approval of every value)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Body, HTTPException, Query
from psycopg.types.json import Jsonb

from api import auth, messages
from api.http import ts
from api.routers.contribute import recorded_label
from db.connect import connect

router = APIRouter()


@router.get("/provenance/exchange/{exchange_id}")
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
            raise HTTPException(404, messages.NO_EXCHANGE)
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
                        "approver"], r[22:29])),
            "approved_at": ts(r[29]),
        },
        "candidates": cands,
    }


@router.get("/provenance/processes")
def provenance_processes(q: str = "", source: str | None = None,
                         limit: Annotated[int, Query(ge=1, le=500)] = 50):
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
                    (f"%{q}%", f"%{q}%", source, source, limit))
        rows = cur.fetchall()
    return [{"id": r[0], "name": r[1], "state_code": r[2], "year": r[3], "synthetic": r[4], "gapfill_level": r[5],
             "status": r[6], "n_exchanges": r[7], "dqi_mean": float(r[8]) if r[8] is not None else None} for r in rows]


@router.get("/provenance/process/{process_id}")
def provenance_process(process_id: str):
    """One process with every exchange, its source and pedigree (one click further: /provenance/exchange/{id})."""
    with connect() as c, c.cursor() as cur:
        cur.execute("""SELECT id, name, state_code, year, tech_route, is_synthetic, gapfill_level, status,
                              reference_flow, reference_amount FROM process WHERE id = %s""", (process_id,))
        p = cur.fetchone()
        if not p:
            raise HTTPException(404, messages.NO_PROCESS)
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


@router.get("/provenance/signoff")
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
                        "checked_at": ts(chk["checked_at"]),
                        "flags": [{"provenance_id": f["provenance_id"], "page": f["page"], "issues": f["issues"]}
                                  for f in c["flags"]]}})
    return out


@router.post("/provenance/signoff")
def signoff(body: Annotated[dict, Body()], _admin: auth.Admin):
    """Reviewer signs off every not-yet-approved value of one source after checking them on this page.
    The reviewer is the signed-in admin (A-C-03); a 'reviewer' in the body is ignored."""
    sid, reviewer = body.get("source_id"), recorded_label(_admin)
    if not sid or not isinstance(sid, str):
        raise HTTPException(422, {"detail": messages.SOURCE_REQUIRED, "code": "invalid_input",
                                  "fields": [{"path": "source_id", "message": "Choose a source."}]})
    with connect() as c, c.transaction(), c.cursor() as cur:
        cur.execute("SELECT 1 FROM source WHERE id = %s", (sid,))
        if not cur.fetchone():
            raise HTTPException(404, messages.NO_SOURCE)
        cur.execute("""SELECT 1 FROM exchange x JOIN process p ON p.id = x.process_id
                       JOIN provenance pv ON pv.id = x.provenance_id WHERE pv.source_id = %s AND p.is_synthetic
                       LIMIT 1""", (sid,))
        if cur.fetchone():                           # synthetic values are never approved (A-PV-02)
            raise HTTPException(409, {"detail": messages.SYNTHETIC_SOURCE, "code": "synthetic"})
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
