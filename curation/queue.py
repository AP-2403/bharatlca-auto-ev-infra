"""N3 review queue (PDF Fig. 2 step 5 "Approve: human sign-off, DQI set"; dashboard /review).

  load(conn, run)          every value of a pipeline run -> review_item (pending), with its checks
  refresh(conn, run)       re-checked run -> new check results on its still-pending items (audit-logged)
  queue(conn, status)      the queue
  decide(conn, id, ...)    approve (pedigree required; refused on a hard failure; a flag needs a note), reject or
                           re_extract; each decision is written to audit_log
  to_template(conn, ...)   approved values of one company-year -> a process template, sent through the five
                           Contribute steps like any other dataset (nothing enters the engine without review)

Assumptions register:
  A-N3-08  Approved N3 values enter the engine only through a process template sent to Contribute (checks, second
           reviewer, release). For a vehicle maker the template is the plant-gate process of A-M-23:
           (Scope 1 + Scope 2) / production, with production = total energy / energy intensity when both are
           approved (the more precise printed intensity), else the printed GHG intensity. Gap-filling level 3
           (Indian disclosure via N3); pedigree = the worst score per indicator across the values used.
"""
from __future__ import annotations

import json
import re

import psycopg
from psycopg.types.json import Jsonb

from curation import checks as ck
from curation import spec

DECISIONS = ("approve", "reject", "re_extract")
STATUS = {"approve": "approved", "reject": "rejected", "re_extract": "re_extract"}
PEDIGREE = ("reliability", "completeness", "temporal", "geographic", "technological")


class ReviewError(ValueError):
    pass


def ensure(cur) -> None:
    """Columns added after the first schema (idempotent, for databases created before N3)."""
    cur.execute("""ALTER TABLE review_item ADD COLUMN IF NOT EXISTS pedigree JSONB;
                   ALTER TABLE review_item ADD COLUMN IF NOT EXISTS note TEXT;
                   ALTER TABLE review_item ADD COLUMN IF NOT EXISTS run_id TEXT""")


def load(conn: psycopg.Connection, run: dict) -> int:
    """Queue every value of a run; values already queued for the same document, run and key are skipped."""
    n = 0
    with conn.transaction(), conn.cursor() as cur:
        ensure(cur)
        cur.execute("SELECT 1 FROM source WHERE id = %s", (run["doc"]["source_id"],))
        if cur.fetchone() is None:
            raise ReviewError(f"source {run['doc']['source_id']!r} is not in the source register (data/sources.csv)")
        for it in run["items"]:
            extracted = {k: it.get(k) for k in ("entity", "quantity", "period", "value", "unit", "output",
                                                "value_canonical", "quoted_span", "extractor", "second_value")}
            extracted["unit_canonical"] = spec.QUANTITIES[it["quantity"]]["unit"] if it["quantity"] in spec.QUANTITIES \
                else None
            cur.execute("""SELECT 1 FROM review_item WHERE run_id = %s AND extracted->>'quantity' = %s
                           AND extracted->>'period' = %s AND page = %s AND extracted->>'value' = %s""",
                        (run["run_id"], it["quantity"], it["period"], str(it["page"]), str(it["value"])))
            if cur.fetchone():
                continue
            cur.execute("""INSERT INTO review_item (source_id, doc_sha256, page, table_ref, extracted, model_version,
                                                    check_results, run_id)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                        (run["doc"]["source_id"], run["doc"]["sha256"], str(it["page"]), it["table_ref"],
                         Jsonb(extracted), it.get("model_version") or it.get("extractor"), Jsonb(it["checks"]),
                         run["run_id"]))
            rid = cur.fetchone()[0]
            cur.execute("""INSERT INTO audit_log (actor, action, object_type, object_id, after)
                           VALUES (%s, 'n3_extracted', 'review_item', %s, %s)""",
                        (it.get("extractor") or "n3", str(rid),
                         Jsonb({"run_id": run["run_id"], "hard_failed": [c["check"] for c in
                                                                         ck.hard_failures(it["checks"])]})))
            n += 1
    return n


def _row(r: tuple) -> dict:
    (i, sid, sha, page, ref, ext, mv, cr, status, reviewer, decided, ped, note, run_id) = r
    return {"id": i, "source_id": sid, "doc_sha256": sha, "page": page, "table_ref": ref, "extracted": ext,
            "model_version": mv, "checks": cr, "status": status, "reviewer": reviewer,
            "decided_at": decided.isoformat() if decided else None, "pedigree": ped, "note": note, "run_id": run_id,
            "hard_failed": bool(ck.hard_failures(cr)), "flagged": bool(ck.flags(cr))}


_COLS = ("id, source_id, doc_sha256, page, table_ref, extracted, model_version, check_results, status, reviewer, "
         "decided_at, pedigree, note, run_id")


def get(conn: psycopg.Connection, item_id: int) -> dict:
    with conn.cursor() as cur:
        ensure(cur)
        cur.execute(f"SELECT {_COLS} FROM review_item WHERE id = %s", (item_id,))
        r = cur.fetchone()
    if r is None:
        raise LookupError(f"no review item {item_id}")
    return _row(r)


def refresh(conn: psycopg.Connection, run: dict) -> int:
    """After a re-check (pipeline recheck), give the run's pending items their new check results. Decided items keep
    the checks they were decided on."""
    n = 0
    with conn.transaction(), conn.cursor() as cur:
        ensure(cur)
        for it in run["items"]:
            cur.execute("""SELECT id, check_results FROM review_item WHERE run_id = %s AND status = 'pending'
                           AND extracted->>'quantity' = %s AND extracted->>'period' = %s AND page = %s
                           AND extracted->>'value' = %s""",
                        (run["run_id"], it["quantity"], it["period"], str(it["page"]), str(it["value"])))
            for rid, old in cur.fetchall():
                if old == it["checks"]:
                    continue
                cur.execute("""UPDATE review_item SET check_results = %s,
                               extracted = extracted || jsonb_build_object('value_canonical', %s::float8)
                               WHERE id = %s""", (Jsonb(it["checks"]), it.get("value_canonical"), rid))
                cur.execute("""INSERT INTO audit_log (actor, action, object_type, object_id, before, after)
                               VALUES ('n3', 'n3_rechecked', 'review_item', %s, %s, %s)""",
                            (str(rid), Jsonb({"checks": old}), Jsonb({"checks": it["checks"]})))
                n += 1
    return n


def queue(conn: psycopg.Connection, status: str | None = "pending") -> list[dict]:
    with conn.cursor() as cur:
        ensure(cur)
        cur.execute(f"SELECT {_COLS} FROM review_item" + (" WHERE status = %s" if status else "")
                    + " ORDER BY source_id, extracted->>'period' DESC, id", (status,) if status else ())
        return [_row(r) for r in cur.fetchall()]


def decide(conn: psycopg.Connection, item_id: int, reviewer: str, decision: str, pedigree: dict | None = None,
           note: str | None = None, assisted: bool = False) -> dict:
    """`assisted`: the reviewer approved the scores and note the rules suggested (curation/assist.py, A-N3-13);
    the audit log says so."""
    reviewer = (reviewer or "").strip()
    if not reviewer:
        raise ReviewError("reviewer is required")
    if reviewer.lower() in {"system", "n3", "gemini"} or reviewer.lower().startswith(("rule:", "etl:")):
        raise ReviewError("the reviewer must be a person (PDF Fig. 2: human sign-off)")
    if decision not in DECISIONS:
        raise ReviewError(f"decision must be one of {DECISIONS}")
    it = get(conn, item_id)
    if it["status"] != "pending":
        raise ReviewError(f"item {item_id} is {it['status']}: only pending items can be decided")
    if decision == "approve":
        hard = ck.hard_failures(it["checks"])
        if hard:
            raise ReviewError("failed checks cannot be approved (reject or re-extract): "
                              + "; ".join(f"{c['check']}: {c['message']}" for c in hard))
        if ck.flags(it["checks"]) and not (note or "").strip():
            raise ReviewError("flagged value: write a note saying why it is approved ("
                              + "; ".join(c["message"] for c in ck.flags(it["checks"])) + ")")
        if not pedigree or set(pedigree) != set(PEDIGREE) or \
                not all(isinstance(v, int) and 1 <= v <= 5 for v in pedigree.values()):
            raise ReviewError(f"set the data-quality pedigree: {', '.join(PEDIGREE)}, each 1 (best) to 5")
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("""UPDATE review_item SET status = %s, reviewer = %s, decided_at = now(), pedigree = %s, note = %s
                       WHERE id = %s AND status = 'pending'""",
                    (STATUS[decision], reviewer, Jsonb(pedigree) if pedigree else None, note, item_id))
        cur.execute("""INSERT INTO audit_log (actor, action, object_type, object_id, before, after)
                       VALUES (%s, %s, 'review_item', %s, %s, %s)""",
                    (reviewer, f"n3_{STATUS[decision]}", str(item_id), Jsonb({"status": "pending"}),
                     Jsonb({"status": STATUS[decision], "pedigree": pedigree, "note": note}
                           | ({"assisted": True} if assisted else {}))))
    return get(conn, item_id)


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


OPEN_STATUSES = ("submitted", "checks_passed", "approved")      # a submission still on its way to a release


def template_id(entity: str, period: str) -> str:
    """The id of the process a company-year becomes (to_template): one per company and reporting year."""
    return f"vehicle-assembly-{_slug(entity)}-n3-in-{int(period[:4])}"


def open_submission(conn: psycopg.Connection, entity: str, period: str) -> int | None:
    """The submission this company-year was already sent as and that is still open (waiting for checks, the second
    review or a release), or None. A rejected or failed one does not count: the year can be sent again."""
    try:
        pid = template_id(entity, period)
    except (TypeError, ValueError):
        return None
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM submission WHERE template_kind = 'process' AND status = ANY(%s) "
                    "AND payload->'processes' @> %s::jsonb ORDER BY id DESC LIMIT 1",
                    (list(OPEN_STATUSES), json.dumps([{"id": pid}])))
        row = cur.fetchone()
    return row[0] if row else None


def ready(conn: psycopg.Connection) -> list[dict]:
    """Company-years whose approved values are enough for a template; `submission` is the open submission a year
    was already sent as (None when it can be sent)."""
    out: dict[tuple, dict] = {}
    for it in queue(conn, "approved"):
        e = it["extracted"]
        d = out.setdefault((e["entity"], e["period"]), {"entity": e["entity"], "period": e["period"],
                                                        "source_id": it["source_id"], "quantities": []})
        d["quantities"].append(e["quantity"])
    for d in out.values():
        q = set(d["quantities"])
        d["ready"] = {"scope1", "scope2"} <= q and bool(q & {"ghg_intensity_physical", "energy_intensity_physical"}) \
            and ("ghg_intensity_physical" in q or "energy_total" in q)
        d["submission"] = open_submission(conn, d["entity"], d["period"])
    return sorted(out.values(), key=lambda d: (d["entity"], d["period"]))


def to_template(conn: psycopg.Connection, entity: str, period: str) -> dict:
    """A-N3-08: approved values of one company-year -> process template (vehicle makers)."""
    import csv

    from ingestion.etl.brsr import ROOT
    items = {}
    for it in queue(conn, "approved"):
        e = it["extracted"]
        if e["entity"] == entity and e["period"] == period:
            items.setdefault(e["quantity"], it)
    if not items:
        raise LookupError(f"no approved values for {entity} {period}")
    need = {"scope1", "scope2"}
    if not need <= set(items):
        raise ReviewError(f"approve Scope 1 and Scope 2 first (have: {sorted(items)})")
    outs = {spec.output(i["extracted"].get("output")) for q, i in items.items() if q.endswith("_physical")}
    if outs != {"vehicle"}:
        raise ReviewError(f"templates are built for vehicle makers only so far (output {outs}); "
                          "other sectors need a flow mapping (A-N3-08)")
    v = {q: i["extracted"]["value_canonical"] for q, i in items.items()}
    ghg = v["scope1"] + v["scope2"]
    if "energy_total" in v and "energy_intensity_physical" in v:
        prod = v["energy_total"] / v["energy_intensity_physical"]
        used = ["scope1", "scope2", "energy_total", "energy_intensity_physical"]
        how = f"({v['scope1']:,.0f} + {v['scope2']:,.0f}) t / ({v['energy_total']:,.0f} GJ / {v['energy_intensity_physical']} GJ per vehicle)"
    elif "ghg_intensity_physical" in v:
        prod = ghg / v["ghg_intensity_physical"]
        used = ["scope1", "scope2", "ghg_intensity_physical"]
        how = f"printed GHG intensity {v['ghg_intensity_physical']} t per vehicle"
    else:
        raise ReviewError("approve the energy total and intensity, or the GHG intensity")
    ped = {k: max(items[q]["pedigree"][k] for q in used) for k in PEDIGREE}
    src = items["scope1"]["source_id"]
    with open(ROOT / "data" / "sources.csv", newline="") as f:
        reg = {r["id"]: r for r in csv.DictReader(f)}
    s = reg.get(src)
    if s is None:
        raise ReviewError(f"source {src!r} is not in data/sources.csv")
    year = int(period[:4])
    pages = ", ".join(sorted({items[q]["page"] for q in used}, key=lambda p: int(p) if p.isdigit() else 0))
    prov = {"source_id": src, "page": pages, "table_ref": "BRSR Principle 6 Q1, Q7 (N3: "
            + ", ".join(sorted({items[q]["model_version"] or "" for q in used})) + ")",
            "quoted_span": " | ".join(items[q]["extracted"]["quoted_span"] for q in used),
            "doc_sha256": items["scope1"]["doc_sha256"],
            "extractor": items["scope1"]["extracted"].get("extractor")}
    from validation import cs_a_production as csp
    return {
        "template_version": "1.0", "submitter": "n3",
        "sources": [{"id": src, "title": s["title"], "publisher": s["publisher"], "tier": int(s["tier"]),
                     "licence": s["licence"]}],
        "flows": [next(f for t in csp.templates() for f in t["flows"] if f["id"] == i)
                  for i in ("vehicle-assembly", "co2-fossil-air")],
        "processes": [{"id": template_id(entity, period),
                       "name": f"Car manufacturing at the OEM plant gate, {entity}, FY {period} (BRSR Scope 1 + 2, N3)",
                       "reference_flow_id": "vehicle-assembly", "reference_amount": 1, "reference_unit": "item",
                       "state_code": "IN", "year": year, "tech_route": "OEM company average (A-M-23), N3 (A-N3-08): "
                       + how, "gapfill_level": 3,
                       "exchanges": [{"flow_id": "co2-fossil-air", "direction": "output",
                                      "amount": round(ghg / prod, 6), "unit": "t", "pedigree": ped,
                                      "provenance": prov}]}],
    }
