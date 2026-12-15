"""Adding a dataset in five steps (Round 1 PDF §5), every step logged in audit_log, no code change:

    1. fill the template (process, bom or grid; .xlsx or .json)      submit()
    2. run the automatic integration checks                           submit() -> check_results.checks
       (a check that only flags a value, an outlier or a quote not on its page, does not refuse the template:
        the reviewer must write a note to approve it, A-C-10, integration/plausibility.py)
    3. assign a data-quality score                                    submit() proposes it; the reviewer confirms
    4. get reviewer approval (reviewer != submitter)                  decide()
    5. publish in the next versioned release                          release()

Approval loads process and BOM data into PostgreSQL (the data store) with status 'approved' and the reviewer as
approver on every provenance record; grid data goes to Parquet/DuckDB, as the grid contract says. A release writes
every approved submission to the contributed-data folder (data/contrib, or $BHARATLCA_CONTRIB_DIR), which the
engine reads next to the built-in catalogue (validation/cs_a_production.py, engine/scenario.py), records a release
row with a hash of the released data, and marks the submissions and processes 'released'.

Data-quality score (step 3): process templates carry a pedigree per exchange, so the proposed score is the mean of
the five indicators over all exchanges (1 best, 5 worst; same as the Data quality page). BOM and grid templates have
no pedigree fields, so the reviewer assigns the score at approval (A-C-01).

Assumptions register:
  A-C-01  BOM and grid templates carry no pedigree, so their data-quality score (1-5) is assigned by the reviewer
          at step 4 and stored with the submission; process scores are the mean exchange pedigree.
  A-C-02  Four-eyes rule: the reviewer must differ from the submitter. A contributed process, vehicle or grid row
          may not reuse an id (or state-year-scenario key) already in the catalogue or in another approved or
          released submission: corrections come as new ids. A source id that is already in the database must
          come with its stored tier, licence and publisher (pick it as an existing source); a template cannot
          give a known source a better tier.
  A-C-03  Who is recorded. Through the web API, the submitter of a dataset, the reviewer who approves or rejects it,
          the person who publishes a release, the reviewer of an N3 value and the reviewer of a provenance sign-off
          are the signed-in account (an editor or admin submits, an admin decides), recorded by a public label:
          its display name and account number, 'Name (#12)' (account_label()); a missing name or one containing
          '@' is shown as 'account (#12)'. The sign-in email is never recorded, because these records are public.
          A name typed into a request is ignored. The four-eyes rule (A-C-02) compares the account numbers, so it
          means two different admin accounts even if one renames itself. The command line below still takes
          names, for an operator working on the database directly; those are compared as typed (ignoring case).
          The confidential vault's 'contributor' is the supplier company, not a person, and is kept as entered
          (the vault stores it only as a salted hash).
  A-C-04  Size limits on the web: a template sent as JSON is at most 2 MB and an uploaded file at most 5 MB
          (MAX_PAYLOAD_BYTES, MAX_UPLOAD_BYTES); larger ones are refused (413) before anything is checked. A file
          upload must state its size (Content-Length; refused with 411 otherwise), and is read only after the
          sender is known to be an admin.
  A-C-05  "Check without saving" (check()) runs exactly the checks and the proposed data-quality score of steps
          2-3 inside a database transaction that is always rolled back, so nothing is stored or logged; only a
          submission (submit()) starts the logged five steps.
  A-C-06  The pedigree hints in the Add data form (web/src/db/add/) paraphrase the pedigree matrix of Weidema &
          Wesnaes (1996, integration/pedigree.py) for scores 1 and 5 of each indicator; a reminder, not a new rule.
  A-C-07  Synthetic (made-up test) data can pass the five steps so it can be tried out in the calculator, where it
          stays badged as synthetic, but approving the submission never signs off its values: the provenance
          records of a synthetic process or vehicle keep no approver, as for a provenance sign-off (A-PV-02).
  A-C-08  The database is the record of released contributions. The released submissions' templates are kept in
          table submission; the contributed-data folder the engine reads is a copy that each release rewrites
          from the database (all released submissions, not only the new ones). The grid key check (A-C-02) and
          a release's data hash read the database, so every running copy of the API agrees on them. The hash is
          sha256 over data/processed, data/templates and each released template as '<kind>-<id>.json' (sorted,
          indent 1, sorted keys): the same bytes the folder holds, so the folder alone reproduces it.
  A-C-09  Who sees submissions. Anyone may list and open approved and released submissions (their data is public
          once a reviewer approved it, A-DB-02), with their checks, score and the public labels of A-C-03;
          submissions that are pending, failed or rejected are shown to admins, and to the editor account that
          submitted them (matched by the account number of its label, A-C-03), and a template itself only
          through the admins' /contribute/{id}/payload.

CLI (also `bharatlca ...` when the package is installed):
    python -m ingestion.contribute add FILE --kind process|bom|grid --submitter NAME
    python -m ingestion.contribute list [--status checks_passed]
    python -m ingestion.contribute decide ID --reviewer NAME --approve|--reject [--dq 2.5] [--note TEXT]
    python -m ingestion.contribute release --actor NAME [--version v1.0.0] [--notes TEXT]
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from integration import geo, plausibility
from integration.validate import check_bom_payload, check_process_payload, check_schema

ROOT = Path(__file__).resolve().parents[1]
KINDS = ("process", "bom", "grid")
TEMPLATE_VERSION = "1.0"
MAX_PAYLOAD_BYTES, MAX_UPLOAD_BYTES = 2_000_000, 5_000_000          # A-C-04
PUBLIC_STATUSES = ("approved", "released")                          # A-C-09
_ACCOUNT = re.compile(r"\(#(\d+)\)$")


class ContributeError(ValueError):
    pass


def contrib_dir() -> Path:
    return Path(os.environ.get("BHARATLCA_CONTRIB_DIR", ROOT / "data" / "contrib"))


def account_label(name: str | None, account_id: int) -> str:
    """How a signed-in account (editor or admin) is recorded (A-C-03): display name and account number, never the
    sign-in email. A missing name, or one that looks like an email, becomes the neutral word 'account'."""
    n = " ".join(name.split())[:60] if isinstance(name, str) else ""
    if not n or "@" in n:
        n = "account"
    return f"{n} (#{int(account_id)})"


def same_person(a: str, b: str) -> bool:
    """Four-eyes comparison (A-C-02, A-C-03): account numbers when both labels carry one, else the names."""
    ma, mb = _ACCOUNT.search(a.strip()), _ACCOUNT.search(b.strip())
    if ma and mb:
        return ma.group(1) == mb.group(1)
    return a.strip().lower() == b.strip().lower()


def released_payloads(kind: str) -> list[dict]:
    """Payloads of released submissions of one kind, oldest first (read by the engine)."""
    d = contrib_dir()
    return [json.loads(p.read_text()) for p in sorted(d.glob(f"{kind}-*.json"), key=lambda p: int(p.stem.split("-")[1]))]


# ---------------------------------------------------------------- step 1: template -> payload
def _rows(ws) -> list[dict]:
    head = [str(c.value).rstrip("*") if c.value is not None else None for c in ws[1]]
    out = []
    for row in ws.iter_rows(min_row=3, values_only=True):            # row 2 is help text
        if all(v is None or (isinstance(v, str) and not v.strip()) for v in row):
            continue
        out.append({h: v for h, v in zip(head, row, strict=False) if h and v is not None and v != ""})
    return out


def _bool(v: Any) -> bool:
    return v if isinstance(v, bool) else str(v).strip().lower() in ("true", "1", "yes", "y")


def xlsx_to_payload(kind: str, data: bytes, submitter: str) -> dict:
    """Convert a filled Excel template (scripts/build_templates.py layout) to the JSON contract."""
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(data), data_only=True)
    base = {"template_version": TEMPLATE_VERSION, "submitter": submitter}
    if kind == "process":
        sources = _rows(wb["sources"])
        for s in sources:
            s["tier"] = int(s["tier"])
            if "year" in s:
                s["year"] = int(s["year"])
        flows = _rows(wb["flows"])
        procs = _rows(wb["processes"])
        for p in procs:
            p["year"] = int(p["year"])
            p["reference_amount"] = float(p["reference_amount"])
            if "is_synthetic" in p:
                p["is_synthetic"] = _bool(p["is_synthetic"])
            if "gapfill_level" in p:
                p["gapfill_level"] = int(p["gapfill_level"])
            p["exchanges"] = []
        by_id = {p["id"]: p for p in procs}
        ped_keys = ("reliability", "completeness", "temporal", "geographic", "technological")
        for e in _rows(wb["exchanges"]):
            pid = e.pop("process_id", None)
            if pid not in by_id:
                raise ContributeError(f"exchanges sheet: process_id {pid!r} is not on the processes sheet")
            ex = {k: e[k] for k in ("flow_id", "direction", "unit", "provider_process_id", "parameter") if k in e}
            ex["amount"] = float(e["amount"])
            if "basic_uncertainty" in e:
                ex["basic_uncertainty"] = float(e["basic_uncertainty"])
            ex["pedigree"] = {k: int(e[f"dqi_{k}"]) for k in ped_keys if f"dqi_{k}" in e}
            ex["provenance"] = {k: str(e[k]) for k in ("source_id", "page", "table_ref", "quoted_span") if k in e}
            by_id[pid]["exchanges"].append(ex)
        return base | {"sources": sources, "flows": flows, "processes": procs}
    if kind == "bom":
        vs = _rows(wb["vehicle"])
        if len(vs) != 1:
            raise ContributeError(f"vehicle sheet: exactly one vehicle per template, found {len(vs)}")
        v = vs[0]
        v["provenance"] = {"source_id": str(v.pop("source_id", ""))}
        for k in ("kerb_mass_kg", "lab_energy", "battery_kwh"):
            if k in v:
                v[k] = float(v[k])
        if "is_synthetic" in v:
            v["is_synthetic"] = _bool(v["is_synthetic"])
        bom = []
        for b in _rows(wb["bom"]):
            line = {k: b[k] for k in ("component", "material_flow_id", "origin", "battery_id") if k in b}
            line["mass_kg"] = float(b["mass_kg"])
            line["provenance"] = {k: str(b[k]) for k in ("source_id", "page", "quoted_span") if k in b}
            bom.append(line)
        return base | {"vehicle": v, "bom": bom}
    if kind == "grid":
        out: dict[str, Any] = base | {"source_id": None}
        sy = _rows(wb["state_year"])
        for r in sy:
            r["year"] = int(r["year"])
            for k in ("ef_production", "ef_consumption", "td_loss"):
                r[k] = float(r[k])
            if "is_synthetic" in r:
                r["is_synthetic"] = _bool(r["is_synthetic"])
        tod = [{"year": int(r["year"]), "hour": int(r["hour"]), "pi": float(r["pi"])} for r in _rows(wb["tod_profile"])]
        ch = [{"profile": str(r["profile"]), "hour": int(r["hour"]), "w": float(r["w"])}
              for r in _rows(wb["charging_profile"])]
        readme = wb["README"]
        for row in readme.iter_rows(values_only=True):                # optional 'source_id' line on README
            if row and isinstance(row[0], str) and row[0].strip().lower() == "source_id" and len(row) > 1:
                out["source_id"] = row[1]
        for k, v in (("state_year", sy), ("tod_profile", tod), ("charging_profile", ch)):
            if v:
                out[k] = v
        return out
    raise ContributeError(f"kind must be one of {KINDS}")


def read_template(kind: str, filename: str, data: bytes, submitter: str) -> dict:
    if filename.lower().endswith(".json"):
        payload = json.loads(data)
        if not isinstance(payload, dict):
            raise ContributeError("the .json file must hold one template object")
        payload.setdefault("submitter", submitter)
        return payload
    if filename.lower().endswith((".xlsx", ".xlsm")):
        import zipfile
        try:
            return xlsx_to_payload(kind, data, submitter)
        except zipfile.BadZipFile as e:                 # not an Excel file, or a damaged one
            raise ContributeError("this file is not a readable Excel workbook; save it again as .xlsx") from e
    raise ContributeError("upload a .xlsx or .json filled template")


# ---------------------------------------------------------------- step 2-3: checks and data-quality score
def _known(cur) -> tuple[dict[str, str], set[str], set[str], set[str]]:
    cur.execute("SELECT id, unit FROM flow")
    flows = dict(cur.fetchall())
    cur.execute("SELECT id FROM source")
    sources = {r[0] for r in cur.fetchall()}
    cur.execute("SELECT id FROM process")
    procs = {r[0] for r in cur.fetchall()}
    cur.execute("SELECT id FROM vehicle")
    vehicles = {r[0] for r in cur.fetchall()}
    return flows, sources, procs, vehicles


def _r(check: str, passed: bool, message: str = "") -> dict:
    return {"check": check, "passed": passed, "message": message}


def _source_tiers(cur) -> dict[str, int]:
    cur.execute("SELECT id, tier FROM source")
    return dict(cur.fetchall())


def _catalogue_ids() -> tuple[set[str], set[str]]:
    """Process and vehicle ids of the engine catalogue (built-in templates + released contributions)."""
    from validation import cs_a_production as csp
    procs = {p["id"] for t in csp.templates() for p in t["processes"]}
    return procs, {v["vehicle"]["id"] for v in csp.vehicles()}


def _grid_keys() -> set[tuple]:
    from engine import scenario as scn
    g = scn.grid_table()
    return set(zip(g["state_code"], g["year"].astype(int), g["scenario"], strict=True))


def _row_key(r: dict) -> tuple:
    return geo.normalise(r["state_code"]), int(r["year"]), r["scenario"]


def _db_grid_keys(cur, exclude: int | None = None) -> dict[tuple, int]:
    """State-year-scenario keys of grid submissions already approved or released, from the database (A-C-08), so
    the check does not depend on which running copy holds the released files. Key -> submission id."""
    cur.execute("SELECT id, payload FROM submission WHERE template_kind = 'grid' AND status IN ('approved', 'released')"
                " AND id IS DISTINCT FROM %s ORDER BY id", (exclude,))
    out: dict[tuple, int] = {}
    for sid, p in cur.fetchall():
        for r in (p or {}).get("state_year", []):
            try:
                out.setdefault(_row_key(r), sid)
            except (KeyError, TypeError, ValueError):
                continue
    return out


def _stored_sources(cur, payload: dict) -> list[dict]:
    """A source id already in the database must come with its stored tier, licence and publisher (A-C-02): the
    loader keeps the stored row (ON CONFLICT DO NOTHING), so a template must not claim a better tier for it."""
    srcs = [s for s in payload.get("sources", []) if isinstance(s, dict) and isinstance(s.get("id"), str)]
    cur.execute("SELECT id, tier, licence, publisher FROM source WHERE id = ANY(%s)", ([s["id"] for s in srcs],))
    stored = {r[0]: r[1:] for r in cur.fetchall()}
    out = []
    for s in srcs:
        if s["id"] not in stored:
            continue
        tier, lic, pub = stored[s["id"]]
        diff = [f"{k} {s.get(k)!r} (stored: {v!r})" for k, v in (("tier", tier), ("licence", lic), ("publisher", pub))
                if (s.get(k) or None) != (v or None)]
        out.append(_r("unique_id", not diff, f"source {s['id']} already exists with other values: {', '.join(diff)}; "
                                             "choose it as an existing source or give the new source a new id"
                      if diff else f"source {s['id']} matches the stored source"))
    return out


def run_checks(cur, kind: str, payload: dict) -> list[dict]:
    flows, sources, procs, vehicles = _known(cur)
    cat_p, cat_v = _catalogue_ids()
    if kind == "process":
        res = check_process_payload(payload, flows, sources, procs, _source_tiers(cur))
        if all(c["passed"] for c in res):
            dup = sorted({p["id"] for p in payload["processes"]} & (procs | cat_p))
            res.append(_r("unique_id", not dup, f"process ids already in the catalogue: {dup}" if dup
                          else "new process ids"))
            res += [c for c in _stored_sources(cur, payload) if not c["passed"]]
            from scripts.check_sources import ALLOWED, FORBIDDEN_WORDS
            for src in payload.get("sources", []):
                lic = src["licence"]
                ok = lic in ALLOWED and not any(w in lic.lower() for w in FORBIDDEN_WORDS)
                res.append(_r("licence", ok, f"source {src['id']}: licence {lic!r}"
                              + ("" if ok else " not allowed (PDF §5: no licensed database is redistributed)")))
        if all(c["passed"] for c in res):                   # only a template nothing refuses is flagged (A-C-10)
            res += plausibility.outliers(cur, payload, flows) + plausibility.quotes("process", payload)
        return res
    if kind == "bom":
        res = check_bom_payload(payload, flows, sources)
        if all(c["passed"] for c in res):
            vid = payload["vehicle"]["id"]
            res.append(_r("unique_id", vid not in vehicles | cat_v,
                          f"vehicle {vid!r} already in the catalogue" if vid in vehicles | cat_v else "new vehicle id"))
        if all(c["passed"] for c in res):
            res += plausibility.quotes("bom", payload)
        return res
    if kind == "grid":
        res = check_schema("grid", payload)
        if not all(c["passed"] for c in res):
            return res
        if payload["source_id"] not in sources:
            res.append(_r("provenance", False, f"unknown source {payload['source_id']!r} (register it first)"))
        keys = _grid_keys() | set(_db_grid_keys(cur))
        seen: set[tuple] = set()
        for i, r in enumerate(payload.get("state_year", [])):
            where = f"state_year row {i}"
            try:
                code = geo.normalise(r["state_code"])
            except (KeyError, ValueError) as e:
                res.append(_r("reference", False, f"{where}: {e}"))
                continue
            key = (code, r["year"], r["scenario"])
            if key in keys:
                res.append(_r("unique_id", False, f"{where}: {code} {r['year']} {r['scenario']} already in the grid layer"))
            elif key in seen:
                res.append(_r("unique_id", False, f"{where}: {code} {r['year']} {r['scenario']} appears twice"))
            seen.add(key)
            for k in ("ef_production", "ef_consumption"):
                if not 0.0 <= r[k] <= 1.5:
                    res.append(_r("range", False, f"{where}: {k} {r[k]} kg CO2/kWh outside 0-1.5"))
        tod = payload.get("tod_profile", [])
        if tod:
            for y in {r["year"] for r in tod}:
                pis = [r["pi"] for r in tod if r["year"] == y]
                res.append(_r("completeness", len(pis) == 24, f"tod_profile {y}: {len(pis)} hours, expected 24"))
        prof = {}
        for r in payload.get("charging_profile", []):
            prof.setdefault(r["profile"], []).append(r["w"])
        for name, ws in prof.items():
            res.append(_r("balance", len(ws) == 24 and abs(sum(ws) - 1) < 1e-3,
                          f"charging profile {name!r}: {len(ws)} hours, weights sum to {sum(ws):.4f} (expected 24, 1)"))
        if all(c["passed"] for c in res):
            res.append(_r("semantic", True, "state codes, ranges and profile balances OK"))
        return res
    raise ContributeError(f"kind must be one of {KINDS}")


def proposed_dq(kind: str, payload: dict) -> float | None:
    """Step 3: mean exchange pedigree for process templates; None (reviewer assigns) otherwise (A-C-01)."""
    if kind != "process":
        return None
    peds = [v for p in payload.get("processes", []) for e in p.get("exchanges", []) for v in e.get("pedigree", {}).values()]
    return round(sum(peds) / len(peds), 2) if peds else None


def check(conn: psycopg.Connection, kind: str, payload: dict, submitter: str) -> dict:
    """Steps 2-3 without saving (A-C-05): the checks and proposed score submit() would record, nothing stored."""
    if kind not in KINDS:
        raise ContributeError(f"kind must be one of {KINDS}")
    if not isinstance(payload, dict):
        raise ContributeError("the template must be a JSON object")
    payload = dict(payload)
    payload["submitter"] = submitter
    with conn.transaction(force_rollback=True), conn.cursor() as cur:
        checks = run_checks(cur, kind, payload)
    ok = plausibility.hard_ok(checks)
    return {"kind": kind, "submitter": submitter, "passed": ok, "checks": checks,
            "dq_proposed": proposed_dq(kind, payload) if ok else None, "payload": payload}


# ---------------------------------------------------------------- persistence helpers
def _log(cur, actor: str, action: str, sid: int, before: dict | None, after: dict | None) -> None:
    cur.execute("""INSERT INTO audit_log (actor, action, object_type, object_id, before, after)
                   VALUES (%s, %s, 'submission', %s, %s, %s)""",
                (actor, action, str(sid), Jsonb(before) if before is not None else None,
                 Jsonb(after) if after is not None else None))


def _row(cur, sid: int) -> dict:
    cur.execute("""SELECT id, submitter, template_kind, payload, check_results, status, reviewer, release_version,
                          created_at FROM submission WHERE id = %s""", (sid,))
    r = cur.fetchone()
    if r is None:
        raise LookupError(f"submission {sid} not found")
    cr = r[4] or {}
    return {"id": r[0], "submitter": r[1], "kind": r[2], "payload": r[3], "status": r[5], "reviewer": r[6],
            "release_version": r[7], "created_at": r[8].isoformat(), "checks": cr.get("checks", []),
            "dq_score": cr.get("dq_score"), "dq_proposed": cr.get("dq_proposed"), "note": cr.get("note")}


def steps(cur, sid: int) -> list[dict]:
    cur.execute("""SELECT action, actor, at, after FROM audit_log WHERE object_type = 'submission' AND object_id = %s
                   ORDER BY id""", (str(sid),))
    return [{"action": a, "actor": b, "at": c.isoformat(), "detail": d} for a, b, c, d in cur.fetchall()]


def submitted_by(label: str | None, account_id: int | None) -> bool:
    """Whether a recorded submitter label names this account (its "(#id)" suffix, A-C-03)."""
    m = _ACCOUNT.search((label or "").strip())
    return account_id is not None and m is not None and int(m.group(1)) == int(account_id)


def get(conn: psycopg.Connection, sid: int, with_payload: bool = False, public: bool = False,
        own: int | None = None) -> dict:
    """One submission; `public` (anyone who is not an admin) sees approved and released ones only, plus those
    submitted by account `own` (A-C-09)."""
    with conn.cursor() as cur:
        out = _row(cur, sid)
        if public and out["status"] not in PUBLIC_STATUSES and not submitted_by(out["submitter"], own):
            raise LookupError(f"submission {sid} not found")
        out["steps"] = steps(cur, sid)
    if not with_payload:
        out.pop("payload")
    return out


def list_submissions(conn: psycopg.Connection, status: str | None = None, public: bool = False,
                     own: int | None = None) -> list[dict]:
    """Newest first; `public` lists approved and released submissions only, plus those of account `own` (A-C-09)."""
    where, args = [], []
    if status:
        where.append("status = %s")
        args.append(status)
    if public and own is not None:
        where.append(r"(status = ANY(%s) OR btrim(submitter) ~ ('\(#' || %s::bigint || '\)$'))")
        args += [list(PUBLIC_STATUSES), int(own)]
    elif public:
        where.append("status = ANY(%s)")
        args.append(list(PUBLIC_STATUSES))
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM submission" + (" WHERE " + " AND ".join(where) if where else "")
                    + " ORDER BY id DESC", args)
        ids = [r[0] for r in cur.fetchall()]
    return [get(conn, i) for i in ids]


# ---------------------------------------------------------------- steps 1-3
def submit(conn: psycopg.Connection, kind: str, payload: dict, submitter: str) -> dict:
    if kind not in KINDS:
        raise ContributeError(f"kind must be one of {KINDS}")
    if not submitter or not submitter.strip():
        raise ContributeError("submitter is required")
    if not isinstance(payload, dict):
        raise ContributeError("the template must be a JSON object")
    payload = dict(payload)
    payload["submitter"] = submitter
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("INSERT INTO submission (submitter, template_kind, payload) VALUES (%s, %s, %s) RETURNING id",
                    (submitter, kind, Jsonb(payload)))
        sid = cur.fetchone()[0]
        _log(cur, submitter, "1_template_submitted", sid, None, {"kind": kind})
        checks = run_checks(cur, kind, payload)
        ok = plausibility.hard_ok(checks)
        status = "checks_passed" if ok else "checks_failed"
        noted = plausibility.flags(checks)
        _log(cur, "system", "2_checks_run", sid, None,
             {"passed": ok, "failed": [c["message"] for c in checks if not c["passed"] and c not in noted][:20]}
             | ({"for_the_reviewer": [c["message"] for c in noted][:20]} if noted else {}))
        dq = proposed_dq(kind, payload) if ok else None
        if ok:
            _log(cur, "system", "3_dq_scored", sid, None,
                 {"dq_proposed": dq, "rule": "mean exchange pedigree" if dq is not None else "reviewer assigns (A-C-01)"})
        cur.execute("UPDATE submission SET check_results = %s, status = %s WHERE id = %s",
                    (Jsonb({"checks": checks, "dq_proposed": dq, "dq_score": dq}), status, sid))
    return get(conn, sid)


# ---------------------------------------------------------------- step 4
def decide(conn: psycopg.Connection, sid: int, reviewer: str, approve: bool, dq_score: float | None = None,
           note: str | None = None) -> dict:
    from ingestion.templates_loader import load_bom_template, load_process_template
    if not reviewer or not reviewer.strip():
        raise ContributeError("reviewer is required")
    with conn.transaction(), conn.cursor() as cur:
        s = _row(cur, sid)
        if s["status"] != "checks_passed":
            raise ContributeError(f"submission {sid} is {s['status']}: only 'checks_passed' can be decided")
        if same_person(reviewer, s["submitter"]):
            raise ContributeError("the reviewer must be a different person from the submitter (A-C-02)")
        cr = {"checks": s["checks"], "dq_proposed": s["dq_proposed"], "dq_score": s["dq_score"], "note": note}
        if not approve:
            cur.execute("UPDATE submission SET status = 'rejected', reviewer = %s, check_results = %s WHERE id = %s",
                        (reviewer, Jsonb(cr), sid))
            _log(cur, reviewer, "4_rejected", sid, {"status": s["status"]}, {"status": "rejected", "note": note})
            return get(conn, sid)
        dq = dq_score if dq_score is not None else s["dq_proposed"]
        if dq is None:
            raise ContributeError("assign a data-quality score (1-5) for this template kind (A-C-01)")
        if not 1.0 <= float(dq) <= 5.0:
            raise ContributeError("data-quality score must be between 1 (best) and 5 (worst)")
        noted = plausibility.flags(s["checks"] or [])
        if noted and not (note or "").strip():
            raise ContributeError(f"{len(noted)} check{'s' if len(noted) != 1 else ''} flagged this for the reviewer: "
                                  "write a note saying why it is accepted, then approve (A-C-10)")
        cr["dq_score"] = float(dq)
        p = s["payload"]
        cur.execute("SELECT coalesce(max(id), 0) FROM provenance")
        prov0 = cur.fetchone()[0]
        loaded: dict[str, Any] = {}
        if s["kind"] == "process":
            out = load_process_template(conn, p)
            cur.execute("UPDATE process SET status = 'approved' WHERE id = ANY(%s)", (out["processes"],))
            loaded = {"processes": out["processes"], "exchanges": out["exchanges"]}
        elif s["kind"] == "bom":
            out = load_bom_template(conn, p)
            loaded = {"vehicle": out["vehicle"], "lines": out["lines"]}
        else:
            taken = _db_grid_keys(cur, exclude=sid)              # another approval since the checks ran (A-C-02)
            dup = sorted({f"{k[0]} {k[1]} {k[2]} (submission {taken[k]})" for r in p.get("state_year", [])
                          if (k := _row_key(r)) in taken})
            if dup:
                raise ContributeError(f"already approved in another submission: {', '.join(dup)}")
            loaded = {"state_year": len(p.get("state_year", [])), "tod_profile": len(p.get("tod_profile", [])),
                      "charging_profile": len(p.get("charging_profile", []))}
        # Sign off the values this approval loaded, except synthetic ones: never approved as real data (A-C-07)
        cur.execute("""UPDATE provenance SET approver = %s, approved_at = now() WHERE id > %s AND id NOT IN (
                         SELECT x.provenance_id FROM exchange x JOIN process q ON q.id = x.process_id
                          WHERE q.is_synthetic
                         UNION ALL
                         SELECT c.provenance_id FROM exchange_candidate c JOIN exchange x ON x.id = c.exchange_id
                           JOIN process q ON q.id = x.process_id WHERE q.is_synthetic)
                       AND NOT (%s AND %s)""",
                    (reviewer, prov0, s["kind"] == "bom", bool((p.get("vehicle") or {}).get("is_synthetic"))))
        cur.execute("UPDATE submission SET status = 'approved', reviewer = %s, check_results = %s WHERE id = %s",
                    (reviewer, Jsonb(cr), sid))
        _log(cur, reviewer, "4_approved", sid, {"status": s["status"]},
             {"status": "approved", "dq_score": cr["dq_score"], "loaded": loaded, "note": note})
    return get(conn, sid)


# ---------------------------------------------------------------- step 5
def _git_sha() -> str:
    if os.environ.get("GIT_SHA"):
        return os.environ["GIT_SHA"]
    try:
        return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _payload_bytes(payload: dict) -> bytes:
    """A released template as the contributed-data folder holds it (and as the data hash reads it, A-C-08)."""
    return json.dumps(payload, indent=1, sort_keys=True).encode()


def data_hash(released: dict[str, bytes] | None = None) -> str:
    """sha256 over the processed data, the built-in templates and the released contributions (sorted names).

    `released` ({'<kind>-<id>.json': bytes}) gives the released contributions from the database (release() does,
    A-C-08); without it they are read from the contributed-data folder (scripts/release_meta.py, offline)."""
    h = hashlib.sha256()
    for r in (ROOT / "data" / "processed", ROOT / "data" / "templates"):
        for p in sorted(r.rglob("*")) if r.exists() else []:
            if p.is_file() and not p.name.startswith("."):
                h.update(p.name.encode())
                h.update(p.read_bytes())
    if released is None:
        d = contrib_dir()
        released = {p.name: p.read_bytes() for p in (d.rglob("*") if d.exists() else [])
                    if p.is_file() and not p.name.startswith(".")}
    for name in sorted(released):
        h.update(name.encode())
        h.update(released[name])
    return h.hexdigest()


def _next_version(cur) -> str:
    cur.execute("SELECT version FROM release")
    vs = []
    for (v,) in cur.fetchall():
        try:
            vs.append(tuple(int(x) for x in v.lstrip("v").split(".")))
        except ValueError:
            continue
    if not vs:
        return "v0.9.0"
    a, b, c = max(vs)
    return f"v{a}.{b}.{c + 1}"


def release(conn: psycopg.Connection, actor: str, version: str | None = None, notes: str | None = None,
            doi: str | None = None) -> dict:
    """Step 5: publish every approved submission in a new versioned release."""
    if not actor or not actor.strip():
        raise ContributeError("actor is required")
    d = contrib_dir()
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("SELECT id FROM submission WHERE status = 'approved' ORDER BY id")
        ids = [r[0] for r in cur.fetchall()]
        if not ids:
            raise ContributeError("nothing to release: no approved submissions")
        version = version or _next_version(cur)
        cur.execute("SELECT 1 FROM release WHERE version = %s", (version,))
        if cur.fetchone():
            raise ContributeError(f"release {version} exists")
        # Every released template comes from the database, not only the new ones, so the hash and this copy's
        # contributed-data folder cover all releases whichever running copy publishes (A-C-08).
        cur.execute("SELECT id, template_kind, payload FROM submission WHERE status IN ('approved', 'released')"
                    " ORDER BY id")
        rows = cur.fetchall()
        files = {f"{k}-{i}.json": _payload_bytes(p) for i, k, p in rows}
        kinds = {i: k for i, k, _ in rows}
        written = [f"{kinds[sid]}-{sid}.json" for sid in ids]
        d.mkdir(parents=True, exist_ok=True)
        for name, data in files.items():
            f = d / name
            if not f.exists() or f.read_bytes() != data:
                f.write_bytes(data)
        hsh = data_hash(files)
        cur.execute("INSERT INTO release (version, git_sha, data_hash, doi, notes) VALUES (%s,%s,%s,%s,%s)",
                    (version, _git_sha(), hsh, doi, notes))
        cur.execute("UPDATE submission SET status = 'released', release_version = %s WHERE id = ANY(%s)", (version, ids))
        cur.execute("""UPDATE process SET status = 'released' WHERE id IN (
                         SELECT jsonb_array_elements(payload->'processes')->>'id' FROM submission WHERE id = ANY(%s))""",
                    (ids,))
        for sid in ids:
            _log(cur, actor, "5_released", sid, {"status": "approved"}, {"status": "released", "version": version})
        cur.execute("""INSERT INTO audit_log (actor, action, object_type, object_id, after)
                       VALUES (%s, 'release', 'release', %s, %s)""",
                    (actor, version, Jsonb({"submissions": ids, "files": written, "data_hash": hsh})))
    refresh_engine()
    out = next(r for r in list_releases(conn) if r["version"] == version)
    return out | {"files": written}


def list_releases(conn: psycopg.Connection) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT version, git_sha, data_hash, doi, notes, created_at FROM release ORDER BY created_at DESC")
        rows = cur.fetchall()
        out = []
        for v, g, h, doi, n, at in rows:
            cur.execute("SELECT id FROM submission WHERE release_version = %s ORDER BY id", (v,))
            out.append({"version": v, "git_sha": g, "data_hash": h, "doi": doi, "notes": n, "created_at": at.isoformat(),
                        "submissions": [r[0] for r in cur.fetchall()]})
    return out


def sync_released(conn: psycopg.Connection) -> list[str]:
    """Write every released template from the database to this copy's contributed-data folder (A-C-08), so a
    freshly started hosted copy calculates with the same released data as the copy that published it."""
    with conn.cursor() as cur:
        cur.execute("SELECT id, template_kind, payload FROM submission WHERE status = 'released' ORDER BY id")
        rows = cur.fetchall()
    d = contrib_dir()
    d.mkdir(parents=True, exist_ok=True)
    names = []
    for i, k, p in rows:
        f, data = d / f"{k}-{i}.json", _payload_bytes(p)
        if not f.exists() or f.read_bytes() != data:
            f.write_bytes(data)
        names.append(f.name)
    if names:
        refresh_engine()
    return names


def refresh_engine() -> None:
    """Drop the engine caches so released data is used by the next request: the model, the LCI systems built from
    it, their sampled tables, the materials a built vehicle may use and the shared recent results (a release and
    the admin's 'Reload the calculator data' clear the same things, and the old ones do not stay in memory)."""
    from engine import scenario as scn
    from engine import uncertainty as unc
    for f in (scn.grid_table, scn.tod_pi, scn.charging, unc._intensities):
        f.cache_clear()
    try:
        from api import dbexplorer, service
    except ImportError:
        return
    for f in (service._model, service._system, service._materials, service._fuel_dq, service._compare_recent):
        f.cache_clear()
    dbexplorer.clear_cache()


# ---------------------------------------------------------------- CLI
def cli(argv: list[str] | None = None) -> int:
    from db.connect import connect
    ap = argparse.ArgumentParser(prog="bharatlca", description="Add a dataset in five steps (PDF §5).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="steps 1-3: submit a filled template, run checks, propose a data-quality score")
    a.add_argument("file", type=Path)
    a.add_argument("--kind", choices=KINDS, required=True)
    a.add_argument("--submitter", required=True)
    ls = sub.add_parser("list", help="list submissions")
    ls.add_argument("--status")
    dc = sub.add_parser("decide", help="step 4: approve or reject (reviewer != submitter)")
    dc.add_argument("id", type=int)
    dc.add_argument("--reviewer", required=True)
    g = dc.add_mutually_exclusive_group(required=True)
    g.add_argument("--approve", action="store_true")
    g.add_argument("--reject", action="store_true")
    dc.add_argument("--dq", type=float)
    dc.add_argument("--note")
    rl = sub.add_parser("release", help="step 5: publish approved submissions in the next versioned release")
    rl.add_argument("--actor", required=True)
    rl.add_argument("--version")
    rl.add_argument("--notes")
    args = ap.parse_args(argv)
    with connect() as conn:
        try:
            if args.cmd == "add":
                s = submit(conn, args.kind, read_template(args.kind, args.file.name, args.file.read_bytes(),
                                                          args.submitter), args.submitter)
                print(f"submission {s['id']}: {s['status']}; data-quality score {s['dq_proposed']}")
                for c in s["checks"]:
                    if not c["passed"]:
                        print(f"  FAIL [{c['check']}] {c['message']}")
                return 0 if s["status"] == "checks_passed" else 1
            if args.cmd == "list":
                for s in list_submissions(conn, args.status):
                    print(f"{s['id']:5d} {s['kind']:8s} {s['status']:14s} {s['submitter']:20s} {s['release_version'] or ''}")
                return 0
            if args.cmd == "decide":
                s = decide(conn, args.id, args.reviewer, args.approve, args.dq, args.note)
                print(f"submission {s['id']}: {s['status']} by {s['reviewer']} (data quality {s['dq_score']})")
                return 0
            r = release(conn, args.actor, args.version, args.notes)
            print(f"released {r['version']}: submissions {r['submissions']}; data hash {r['data_hash'][:12]}")
            return 0
        except (ContributeError, LookupError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 2


if __name__ == "__main__":
    raise SystemExit(cli())
