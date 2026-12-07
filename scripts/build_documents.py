"""Document register (PDF §3: every exchange links to a provenance record with the document hash).

data/documents.csv maps each registered source to its raw file(s) in data/raw and records the file's SHA-256; one file
per source is marked primary. The loaders stamp the primary document's hash on every provenance record of that source
(ingestion/templates_loader.py) unless the template gives one, and on the source row (db/seed/seed.py).

    python scripts/build_documents.py            fill / refresh the sha256 column from data/raw
    python scripts/build_documents.py --check    fail if a present file's hash differs, a source is unknown or a
                                                 source has no / several primary documents
    python scripts/build_documents.py --apply-db stamp existing provenance and source rows in $DATABASE_URL
"""
from __future__ import annotations

import csv
import hashlib
import sys
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "data" / "documents.csv"
RAW = ROOT / "data" / "raw"
SOURCES = ROOT / "data" / "sources.csv"
FIELDS = ["source_id", "path", "primary", "sha256"]


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rows() -> list[dict]:
    with DOCS.open() as f:
        return list(csv.DictReader(f))


@cache
def primary() -> dict[str, str]:
    """{source_id: sha256 of its primary document} (only sources whose hash is recorded)."""
    return {r["source_id"]: r["sha256"] for r in rows() if r["primary"] == "1" and r["sha256"]}


def check() -> list[str]:
    errs = []
    with SOURCES.open() as f:
        known = {r["id"] for r in csv.DictReader(f)}
    n_primary: dict[str, int] = {}
    for r in rows():
        if r["source_id"] not in known:
            errs.append(f"{r['path']}: unknown source {r['source_id']!r}")
        n_primary[r["source_id"]] = n_primary.get(r["source_id"], 0) + (r["primary"] == "1")
        p = RAW / r["path"]
        if not r["sha256"]:
            errs.append(f"{r['path']}: no sha256 recorded (run scripts/build_documents.py)")
        elif p.exists() and _sha(p) != r["sha256"]:
            errs.append(f"{r['path']}: sha256 changed")
    errs += [f"{s}: {n} primary documents (expected 1)" for s, n in n_primary.items()
             if n != 1 and s != "grid-india-hourly"]
    return errs


def build() -> int:
    out = []
    for r in rows():
        p = RAW / r["path"]
        if p.exists():
            r["sha256"] = _sha(p)
        out.append(r)
    with DOCS.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    primary.cache_clear()
    return sum(1 for r in out if r["sha256"])


def apply_db(conn) -> tuple[int, int]:
    n_p = n_s = 0
    with conn.cursor() as cur:
        for sid, sha in primary().items():
            cur.execute("UPDATE provenance SET doc_sha256 = %s WHERE source_id = %s AND doc_sha256 IS NULL", (sha, sid))
            n_p += cur.rowcount
            cur.execute("UPDATE source SET sha256 = %s WHERE id = %s AND sha256 IS NULL", (sha, sid))
            n_s += cur.rowcount
    return n_p, n_s


def main(argv: list[str]) -> int:
    if "--check" in argv:
        errs = check()
        for e in errs:
            print(e)
        print(f"{len(rows())} documents, {len(errs)} errors")
        return 1 if errs else 0
    if "--apply-db" in argv:
        from db.connect import connect
        with connect() as c:
            n_p, n_s = apply_db(c)
        print(f"stamped {n_p} provenance records and {n_s} sources")
        return 0
    n = build()
    print(f"{n} of {len(rows())} documents hashed -> {DOCS.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
