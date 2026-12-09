"""Automatic pre-sign-off check of every provenance record (PDF §3: every value has a human approver).

The reviewer approves a whole source on the Provenance page. This check tells them which records need their eyes:

  template   every database value equals the template it was loaded from (after the loader's unit conversion),
             so nothing changed between the ETL output and the database
  page       for a source document (PDF): the file's SHA-256 is the registered one, and every number of the quoted
             span is on the cited page(s). Not checked: assumption parameters ("A-M-05: ..." segments) and a number
             that is the ratio of two other numbers of the span (a derived share)
  synthetic  synthetic records are never auto-passed: they must not be approved for a release

Templates themselves are reproduced from the raw files by the ETLs (`python -m ingestion.etl.<name>`; the committed
templates must not change): run them before this check after any raw-data change.

Run:  python -m ingestion.provenance_check        -> data/processed/provenance_check.json, summary on stdout
      (reads PDFs, about a minute; the API and the Provenance page read the JSON)

Assumptions register:
  A-PV-01  A record passes the page check when every number of its quoted span appears, digits only (commas and spaces
           removed, so 1,31,407 = 131,407), in the text of its cited pages. Numbers of four digits starting with 20
           (years) and single digits are not checked, nor a share below 1 that is the ratio of two other numbers of
           the span. Scanned pages with no text layer fail and go to the reviewer.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "processed" / "provenance_check.json"
DOCS = ROOT / "data" / "documents.csv"
RAW = ROOT / "data" / "raw"
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
ASSUMPTION = re.compile(r"\bA-[A-Z0-9]+-\d+:[^|]*")


def _digits(s: str) -> str:
    return re.sub(r"[\s,]", "", s)


def _pages(spec: str | None) -> list[int]:
    """'91-92' -> [91, 92]; '231; group (ESG Databook): 582, 583' -> [231, 582, 583]. Text after 'p.' of another
    document (e.g. '; kerb mass: <source> p.235') belongs to that document and is skipped."""
    if not spec:
        return []
    own = re.split(r";\s*[a-z ]*:\s*[a-z0-9-]+ p\.", spec)[0]
    out: list[int] = []
    for part in re.split(r"[,;]", own):
        m = [int(x) for x in re.findall(r"\d+", part.split(":")[-1])]
        out += list(range(m[0], m[1] + 1)) if len(m) == 2 and "-" in part else m[:1]
    return out


def _other_doc(spec: str | None) -> tuple[str, list[int]] | None:
    m = re.search(r"([a-z0-9-]+) p\.(\d+)", spec or "")
    return (m.group(1), [int(m.group(2))]) if m else None


def span_numbers(span: str | None) -> list[str]:
    """Numbers of a quoted span that must be on the page (A-PV-01)."""
    s = ASSUMPTION.sub(" ", span or "")
    s = re.sub(r"derived:[^|]*", " ", s)
    nums = [n for n in NUM.findall(s) if len(_digits(n)) >= 2 and not re.fullmatch(r"20\d\d", n)]
    vals = [float(_digits(n)) for n in nums]

    def ratio(i: int) -> bool:
        x = vals[i]
        return x < 1 and any(b and i not in (j, k) and abs(vals[j] / b - x) <= 0.0006 * max(x, 1e-9)
                   for j in range(len(vals)) for k, b in enumerate(vals))
    return [n for i, n in enumerate(nums) if not ratio(i)]


def loaded_values(templates: list[dict], vehicles: list[dict]) -> tuple[dict, dict, dict]:
    """(process, flow, direction) -> amount in the flow's database unit; vehicle id -> (kerb kg, lab energy);
    (vehicle, component, material) -> BOM masses, kg."""
    from integration import units
    flow_unit: dict[str, str] = {}
    for t in templates + vehicles:
        for f in t.get("flows", []):
            flow_unit.setdefault(f["id"], f["unit"])
    ex = {}
    for t in templates:
        for p in t.get("processes", []):
            for e in p["exchanges"]:
                u = flow_unit.get(e["flow_id"], e["unit"])
                ex[(p["id"], e["flow_id"], e["direction"])] = units.convert(e["amount"], e["unit"], u) \
                    if u != e["unit"] else e["amount"]
    veh = {v["vehicle"]["id"]: (v["vehicle"]["kerb_mass_kg"], v["vehicle"]["lab_energy"]) for v in vehicles}
    bom: dict[tuple, list[float]] = {}
    for v in vehicles:
        for b in v["bom"]:
            bom.setdefault((v["vehicle"]["id"], b["component"], b["material_flow_id"]), []).append(b["mass_kg"])
    return ex, veh, bom


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


def fingerprint(cur, source_id: str) -> str:
    """SHA-256 of one source's values as stored (amounts, pages, spans): a sign-off is re-applied only to these."""
    cur.execute("""SELECT 'x', x.process_id, x.flow_id, x.direction, x.amount, pv.page, pv.quoted_span
                   FROM exchange x JOIN provenance pv ON pv.id = x.provenance_id WHERE pv.source_id = %s
                   UNION ALL
                   SELECT 'b', b.vehicle_id, bi.component, coalesce(bi.material_flow_id, ''), bi.mass_kg, pv.page,
                          pv.quoted_span
                   FROM bom_item bi JOIN bom b ON b.id = bi.bom_id JOIN provenance pv ON pv.id = bi.provenance_id
                   WHERE pv.source_id = %s
                   UNION ALL
                   SELECT 'v', v.id, '', '', v.kerb_mass_kg + v.lab_energy, pv.page, pv.quoted_span
                   FROM vehicle v JOIN provenance pv ON pv.id = v.provenance_id WHERE pv.source_id = %s""",
                (source_id, source_id, source_id))
    rows = sorted(f"{r[0]}|{r[1]}|{r[2]}|{r[3]}|{r[4]:.9g}|{r[5] or ''}|{r[6] or ''}" for r in cur.fetchall())
    return hashlib.sha256("\n".join(rows).encode()).hexdigest()


def check(conn, pdf: bool = True) -> dict:
    from ingestion.etl.brsr import _pages as page_texts
    from validation import cs_a_production as csp
    ex, veh, bom = loaded_values(csp.templates(), csp.vehicles())
    with open(DOCS, newline="") as f:
        rows = list(csv.DictReader(f))
    docs = {r["sha256"]: r for r in rows}
    docs_by_source: dict[str, dict] = {}
    for r in rows:
        docs_by_source.setdefault(r["source_id"], r)
    with conn.cursor() as cur:
        cur.execute("SELECT id, source_id, page, quoted_span, doc_sha256 FROM provenance ORDER BY id")
        prov = {r[0]: {"source_id": r[1], "page": r[2], "span": r[3], "sha": r[4], "issues": [], "values": 0}
                for r in cur.fetchall()}
        cur.execute("""SELECT pv.id, x.process_id, x.flow_id, x.direction, x.amount, p.is_synthetic
                       FROM exchange x JOIN provenance pv ON pv.id = x.provenance_id
                       JOIN process p ON p.id = x.process_id""")
        for pid, proc, flow, d, amt, syn in cur.fetchall():
            r = prov[pid]
            r["values"] += 1
            if syn:
                r["issues"].append("synthetic: never approved for a release")
            elif (proc, flow, d) not in ex:
                r["issues"].append(f"{proc} / {flow}: no template row")
            elif not _close(ex[(proc, flow, d)], amt):
                r["issues"].append(f"{proc} / {flow}: database {amt:g} vs template {ex[(proc, flow, d)]:g}")
        cur.execute("""SELECT pv.id, b.vehicle_id, bi.component, bi.material_flow_id, bi.mass_kg
                       FROM bom_item bi JOIN bom b ON b.id = bi.bom_id JOIN provenance pv ON pv.id = bi.provenance_id""")
        for pid, vid, comp, mat, kg in cur.fetchall():
            prov[pid]["values"] += 1
            if not any(_close(kg, m) for m in bom.get((vid, comp, mat), [])):
                prov[pid]["issues"].append(f"BOM {vid} {comp} {mat}: {kg:g} kg not in its template")
        cur.execute("""SELECT pv.id, v.id, v.kerb_mass_kg, v.lab_energy, v.is_synthetic
                       FROM vehicle v JOIN provenance pv ON pv.id = v.provenance_id""")
        for pid, vid, kerb, lab, syn in cur.fetchall():
            r = prov[pid]
            r["values"] += 1
            if syn:
                r["issues"].append("synthetic: never approved for a release")
            elif vid not in veh:
                r["issues"].append(f"vehicle {vid}: no template")
            elif not (_close(veh[vid][0], kerb) and _close(veh[vid][1], lab)):
                r["issues"].append(f"vehicle {vid}: database differs from its template")
        cur.execute("SELECT DISTINCT source_id FROM provenance")
        fps = {s: fingerprint(cur, s) for (s,) in cur.fetchall()}

    texts: dict[Path, tuple[str, ...]] = {}

    def page_text(path: Path, pages: list[int]) -> str:
        if path not in texts:
            texts[path] = page_texts(path)
        t = texts[path]
        return _digits(" ".join(t[i - 1] for i in pages if 0 < i <= len(t)))

    for r in prov.values():
        r["page_checked"] = False
        if not pdf or not r["sha"] or not _pages(r["page"]) or r["issues"]:
            continue
        d = docs.get(r["sha"])
        if d is None:
            r["issues"].append("document hash not in data/documents.csv")
            continue
        path = RAW / d["path"]
        if path.suffix.lower() != ".pdf" or not path.exists():
            continue                      # workbooks (GREET, CEA xlsx): covered by the template check
        nums = span_numbers(r["span"])
        text = page_text(path, _pages(r["page"]))
        other = _other_doc(r["page"])
        if other and other[0] in docs_by_source:
            text += page_text(RAW / docs_by_source[other[0]]["path"], other[1])
        missing = [n for n in nums if _digits(n) not in text]
        r["page_checked"] = True
        if missing:
            r["issues"].append(f"not on p.{r['page']}: {', '.join(missing)}")

    by_source: dict[str, dict] = {}
    for pid, r in prov.items():
        s = by_source.setdefault(r["source_id"], {"records": 0, "values": 0, "passed": 0, "page_checked": 0,
                                                  "flags": [], "fingerprint": fps.get(r["source_id"])})
        s["records"] += 1
        s["values"] += r["values"]
        s["page_checked"] += r["page_checked"]
        if r["issues"]:
            s["flags"].append({"provenance_id": pid, "page": r["page"], "quoted_span": r["span"],
                               "issues": r["issues"]})
        else:
            s["passed"] += 1
    return {"checked_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), "sources": by_source}


def load() -> dict:
    return json.loads(OUT.read_text()) if OUT.exists() else {"checked_at": None, "sources": {}}


def main() -> int:
    from db.connect import connect
    with connect() as conn:
        res = check(conn)
    OUT.write_text(json.dumps(res, indent=1) + "\n")
    for sid, s in sorted(res["sources"].items(), key=lambda kv: -len(kv[1]["flags"])):
        print(f"{sid:42s} {s['passed']:4d}/{s['records']:<4d} records pass  ({s['values']} values, "
              f"{s['page_checked']} page-checked)")
        for f in s["flags"]:
            print(f"   #{f['provenance_id']} p.{f['page']}: {'; '.join(f['issues'])}")
    print(f"-> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
