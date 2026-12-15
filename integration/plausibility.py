"""Checks that send a submitted template to the reviewer's eyes (PDF §5, step 2 of adding a dataset).

The integration checks (integration/validate.py) refuse a template that breaks a rule. Two further checks cannot
prove a value wrong, only unusual, so they do not refuse it: they flag it, and a flagged submission can be approved
only with a written note from the reviewer (A-C-10).

  outlier  a process value is compared with the values already in the database for the same product and the same
           input or output (A-C-11)
  quote    the numbers of the quoted words are looked for on the cited page of the source document (A-C-12)

Assumptions register:
  A-C-10  A check result with severity 'flag' does not fail a submission: it reaches the reviewer, who can approve
          it only with a written note (the note is stored with the decision and shown with the submission). Every
          other failed check still refuses the template. Same split as the N3 review (curation/checks.py).
  A-C-11  Outlier comparison. A submitted amount, per unit of product, is compared with the amounts of the same
          flow and direction in processes that make the same product and are already in the database (not
          synthetic, not retired). It is flagged when it is more than twice the highest or less than half the
          lowest of them. A factor of two is wider than the spread between technology routes already loaded for
          one product in most cases and narrower than a unit slip (a factor of 1000) or a per-tonne value entered
          per kg. A product with no earlier value, or only zero values, cannot be compared and is reported as such.
  A-C-12  Quote check of a submitted template. When the source's document is a PDF held on this copy
          (data/documents.csv, data/raw) and the page is given as a number, every number of the quoted words must
          be on the cited page(s), by the rule of the provenance check (A-PV-01); a quote whose numbers are missing
          is flagged. At most 40 pages are read for one submission. A source with no held PDF, a workbook, or a page
          that is not a number is not checked and is counted as such, so the reviewer knows to open the source. The
          template's amount itself is not looked for, because a contributor may have converted the printed unit.
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from integration import units

ROOT = Path(__file__).resolve().parents[1]
DOCS, RAW = ROOT / "data" / "documents.csv", ROOT / "data" / "raw"
OUTLIER_FACTOR = 2.0        # A-C-11
MAX_PAGES = 40              # A-C-12


def _r(check: str, passed: bool, message: str, flag: bool = False) -> dict[str, Any]:
    return {"check": check, "passed": passed, "message": message} | ({"severity": "flag"} if flag else {})


def hard_ok(checks: list[dict]) -> bool:
    """True when nothing refuses the template: every check passed or is only a flag for the reviewer (A-C-10)."""
    return all(c["passed"] or c.get("severity") == "flag" for c in checks)


def flags(checks: list[dict]) -> list[dict]:
    return [c for c in checks if not c["passed"] and c.get("severity") == "flag"]


# ---------------------------------------------------------------- outlier comparison (A-C-11)
def outliers(cur, payload: dict, known_flows: dict[str, str]) -> list[dict]:
    flows = dict(known_flows) | {f["id"]: f["unit"] for f in payload.get("flows", [])}
    products = sorted({p["reference_flow_id"] for p in payload["processes"]})
    cur.execute("""SELECT p.reference_flow, x.flow_id, x.direction, x.amount / p.reference_amount
                   FROM exchange x JOIN process p ON p.id = x.process_id
                   WHERE p.reference_flow = ANY(%s) AND NOT p.is_synthetic AND p.status <> 'retired'
                     AND p.reference_amount > 0 AND x.amount > 0""", (products,))
    seen: dict[tuple, list[float]] = {}
    for ref, flow, direction, per in cur.fetchall():
        seen.setdefault((ref, flow, direction), []).append(per)
    out, compared, alone = [], 0, 0
    for p in payload["processes"]:
        try:
            ref = units.convert(p["reference_amount"], p["reference_unit"], flows[p["reference_flow_id"]])
        except (units.UnitError, KeyError):
            continue
        for i, ex in enumerate(p["exchanges"]):
            earlier = seen.get((p["reference_flow_id"], ex["flow_id"], ex["direction"]))
            if not earlier:
                alone += 1
                continue
            try:
                per = units.convert(ex["amount"], ex["unit"], flows[ex["flow_id"]]) / ref
            except (units.UnitError, KeyError, ZeroDivisionError):
                continue
            compared += 1
            lo, hi = min(earlier), max(earlier)
            if per > hi * OUTLIER_FACTOR or per < lo / OUTLIER_FACTOR:
                unit = f"{flows[ex['flow_id']]} per {flows[p['reference_flow_id']]}"
                have = f"{lo:.4g}" if len(earlier) == 1 else f"{lo:.4g} to {hi:.4g}"
                out.append(_r("outlier", False,
                              f"process {p['id']} exchange {i} ({ex['flow_id']}): {per:.4g} {unit}, but the "
                              f"{len(earlier)} value{'s' if len(earlier) != 1 else ''} already in the database for "
                              f"{p['reference_flow_id']} {'is' if len(earlier) == 1 else 'are'} {have}: "
                              f"{'more than twice the highest' if per > hi * OUTLIER_FACTOR else 'less than half the lowest'}. "
                              "The reviewer writes a note to approve it.", flag=True))
    if not out:
        out.append(_r("outlier", True, f"{compared} value{'s' if compared != 1 else ''} compared with processes "
                                       f"already in the database, none unusual; {alone} with nothing to compare"))
    return out


# ---------------------------------------------------------------- quote on the cited page (A-C-12)
def _documents() -> dict[str, Path]:
    """Source id -> its primary document in data/raw (the first listed when none is marked)."""
    out: dict[str, Path] = {}
    try:
        with DOCS.open(newline="") as f:
            rows = list(csv.DictReader(f))
    except OSError:
        return out
    for r in sorted(rows, key=lambda r: str(r.get("primary", "")).strip().lower() not in ("1", "true", "yes")):
        out.setdefault(r["source_id"], RAW / r["path"])
    return out


def _page_texts(path: Path, pages) -> str | None:
    """Text of the given pages (1-based) of a PDF, or None when it cannot be read."""
    try:
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            return " ".join((pdf.pages[i - 1].extract_text() or "") for i in pages if 0 < i <= len(pdf.pages))
    except Exception:  # noqa: BLE001  a damaged or unreadable file is "not checked", never a crash of the checks
        return None


def _quoted(kind: str, payload: dict) -> list[tuple[str, dict]]:
    """(where, provenance) of every value of a template that cites a source."""
    if kind == "process":
        return [(f"process {p['id']} exchange {i} ({ex['flow_id']})", ex.get("provenance") or {})
                for p in payload.get("processes", []) for i, ex in enumerate(p.get("exchanges", []))]
    v = payload.get("vehicle") or {}
    return [(f"vehicle {v.get('id')}", v.get("provenance") or {})] + [
        (f"bom line {i} ({b.get('component')}/{b.get('material_flow_id')})", b.get("provenance") or {})
        for i, b in enumerate(payload.get("bom", []))]


def quotes(kind: str, payload: dict) -> list[dict]:
    from ingestion.provenance_check import _digits, _other_doc, _pages, span_numbers
    docs = _documents()
    texts: dict[tuple, str | None] = {}
    out, found, unchecked, pages_read = [], 0, 0, 0
    done: dict[tuple, bool | None] = {}
    for where, pv in _quoted(kind, payload):
        key = (pv.get("source_id"), str(pv.get("page") or ""), pv.get("quoted_span") or "")
        if key in done:                                   # the same quote on many rows is read and counted once
            continue
        path = docs.get(key[0])
        pages = _pages(key[1])
        nums = span_numbers(key[2])
        if path is None or path.suffix.lower() != ".pdf" or not path.exists() or not pages or not nums:
            done[key] = None
            unchecked += 1
            continue
        tk = (path, tuple(pages))
        if tk not in texts:
            if pages_read + len(pages) > MAX_PAGES:
                done[key] = None
                unchecked += 1
                continue
            pages_read += len(pages)
            texts[tk] = _page_texts(path, pages)
        text = texts[tk]
        other = _other_doc(key[1])                        # '...; kerb mass: <source> p.235': that page counts too
        if text and other and other[0] in docs and docs[other[0]].suffix.lower() == ".pdf" and docs[other[0]].exists():
            ok = (docs[other[0]], tuple(other[1]))
            if ok not in texts:
                pages_read += 1
                texts[ok] = _page_texts(*ok)
            text += " " + (texts[ok] or "")
        if not text or not text.strip():
            done[key] = None
            unchecked += 1
            continue
        missing = [n for n in nums if _digits(n) not in _digits(text)]
        done[key] = not missing
        if missing:
            out.append(_r("quote", False, f"{where}: {', '.join(missing)} from the quoted words "
                                          f"{'is' if len(missing) == 1 else 'are'} not on page {key[1]} of {key[0]}. "
                                          "The reviewer opens the document and writes a note to approve it.", flag=True))
        else:
            found += 1
    if not out:
        out.append(_r("quote", True, f"{found} quote{'s' if found != 1 else ''} found on the cited page; {unchecked} "
                                     "not checked (no PDF of the source on this copy, or no page number): the "
                                     "reviewer opens the source for those"))
    return out
