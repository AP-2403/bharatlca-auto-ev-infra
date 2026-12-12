"""Human sign-offs kept with the data (PDF §3: every value has an approver), so they survive a database rebuild.

The Provenance page's "Approve all" writes the approver into the database and appends one row here:

  data/signoffs.csv   source_id, reviewer, approved_at, values_approved, fingerprint, note

$BHARATLCA_SIGNOFFS_FILE moves the file: the hosted API image (deploy/api/Dockerfile) cannot write to /app and sets
/tmp/signoffs.csv, a per-copy record that is lost when that copy stops; there the database rows (provenance.approver
and the audit log) are the record of the sign-off (A-DEP-07 in api/hosted.py).

`fingerprint` is the SHA-256 of the source's values as they stood when the reviewer approved them (amounts, pages,
quoted spans; ingestion.provenance_check.fingerprint). `python -m db.seed.seed` re-applies a sign-off only while the
fingerprint is unchanged: a source whose values changed after approval comes back unapproved and must be signed
off again (A-PV-02).

Assumptions register:
  A-PV-02  A sign-off covers exactly the values the reviewer saw: any change of an amount, page or quoted span of that
           source (a re-run ETL, a corrected citation, a released contribution) voids it on the next rebuild.
           Synthetic sources are never signed off.
"""
from __future__ import annotations

import csv
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = Path(os.environ.get("BHARATLCA_SIGNOFFS_FILE") or ROOT / "data" / "signoffs.csv")
FIELDS = ["source_id", "reviewer", "approved_at", "values_approved", "fingerprint", "note"]


def read(path: Path | None = None) -> list[dict]:
    path = path or FILE
    if not path.exists():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def record(row: dict, path: Path | None = None) -> None:
    path = path or FILE
    new = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in FIELDS})


def apply(conn, path: Path | None = None) -> dict:
    """Re-apply the recorded sign-offs whose fingerprint still matches; -> {'applied': [...], 'stale': [...]}."""
    from ingestion.provenance_check import fingerprint
    out: dict[str, list] = {"applied": [], "stale": []}
    latest: dict[str, list[dict]] = {}
    for r in read(path):
        latest.setdefault(r["source_id"], []).append(r)
    with conn.transaction(), conn.cursor() as cur:
        for sid, rows in latest.items():
            fp = fingerprint(cur, sid)
            ok = [r for r in rows if r["fingerprint"] == fp]
            if not ok:
                out["stale"].append(sid)
                continue
            r = ok[-1]
            cur.execute("""UPDATE provenance SET approver = %s, approved_at = %s
                           WHERE source_id = %s AND approver IS NULL""", (r["reviewer"], r["approved_at"], sid))
            out["applied"].append((sid, r["reviewer"], cur.rowcount))
    return out
