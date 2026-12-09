"""N3 accuracy on the gold set (PDF §4.3 item 3: "a held-out gold set of ≥300 values from ≥20 documents,
double-labelled. We report precision, recall and abstention before human review, with 95% confidence intervals").

Gold set: curation/gold/gold.csv, one row per value a person found in a document (all target quantities of the
selected tables, both year columns), labelled twice independently and then adjudicated:

  doc_sha256, source_id, page, quantity, period, unit, value_a, value_b, value   (value = adjudicated)

Scored against the recorded runs (curation/runs) of the same documents and extractor, before any human review:

  precision   correct extracted values / extracted values
  recall      correct extracted values / gold values
  abstention  gold values the extractor did not return / gold values
  after checks: precision of the values with no hard check failure (what the verification layer adds)

95 % intervals: document-level (cluster) bootstrap, 2000 resamples, because values from one report are not
independent (A-N3-09). Inter-labeller agreement = share of rows where value_a = value_b before adjudication.
A document enters the score once one of its rows has an adjudicated value; label a document completely (every row,
empty where the table does not report it) before filling its `value` column.

Assumptions register:
  A-N3-09  A value is correct when it is within 0.1 % of the adjudicated value for the same document, quantity and
           year column. Extracted values with no gold row count as wrong (the gold set lists every target value of
           the tables, so an extra value is a hallucination or a wrong row). Confidence intervals by cluster bootstrap
           over documents.
"""
from __future__ import annotations

import csv
import json
import math
import random
from pathlib import Path

from curation import checks as ck
from curation import spec

ROOT = Path(__file__).resolve().parents[1]
GOLD = ROOT / "curation" / "gold" / "gold.csv"
FIELDS = ["doc_sha256", "source_id", "page", "quantity", "period", "unit", "value_a", "value_b", "value", "note"]
TARGET = {"values": 300, "documents": 20}


def read_gold(path: Path = GOLD) -> list[dict]:
    rows = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            r["period"] = spec.period(r["period"]) or r["period"]
            for k in ("value_a", "value_b", "value"):
                r[k] = float(r[k]) if r.get(k) not in (None, "") else None
            rows.append(r)
    return rows


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-3 * max(abs(b), 1e-12)


def _counts(gold: list[dict], items: list[dict]) -> dict:
    g = {(r["quantity"], r["period"]): r["value"] for r in gold if r["value"] is not None}
    ext = [i for i in items if i.get("value") is not None]
    correct = [i for i in ext if (i["quantity"], i["period"]) in g and _close(i["value"], g[(i["quantity"], i["period"])])]
    got = {(i["quantity"], i["period"]) for i in correct}
    returned = {(i["quantity"], i["period"]) for i in ext}
    passed = [i for i in ext if not ck.hard_failures(i.get("checks", []))]
    passed_ok = [i for i in passed if i in correct]
    return {"gold": len(g), "extracted": len(ext), "correct": len(correct), "found": len(got & set(g)),
            "abstained": len(set(g) - returned), "passed": len(passed), "passed_correct": len(passed_ok)}


def _rates(c: dict) -> dict:
    div = lambda a, b: a / b if b else float("nan")
    return {"precision": div(c["correct"], c["extracted"]), "recall": div(c["found"], c["gold"]),
            "abstention": div(c["abstained"], c["gold"]), "precision_after_checks": div(c["passed_correct"],
                                                                                         c["passed"])}


def score(gold: list[dict], runs: list[dict], n_boot: int = 2000, seed: int = 0) -> dict:
    """gold rows and run records (one per document; latest run of each document is used)."""
    by_doc_gold: dict[str, list[dict]] = {}
    for r in gold:
        by_doc_gold.setdefault(r["doc_sha256"], []).append(r)
    # a document is scored once it is adjudicated (any row has a value): blank template rows are not labels
    by_doc_gold = {d: rows for d, rows in by_doc_gold.items() if any(r["value"] is not None for r in rows)}
    latest = {}
    for run in sorted(runs, key=lambda x: x["run_id"]):
        latest[run["doc"]["sha256"]] = run
    docs = [d for d in by_doc_gold if d in latest]
    per = {d: _counts(by_doc_gold[d], latest[d]["items"]) for d in docs}

    def total(ds):
        t: dict[str, int] = {}
        for d in ds:
            for k, v in per[d].items():
                t[k] = t.get(k, 0) + v
        return t

    point = _rates(total(docs)) if docs else {}
    rng = random.Random(seed)
    boots: dict[str, list[float]] = {k: [] for k in point}
    for _ in range(n_boot if len(docs) > 1 else 0):
        rr = _rates(total([rng.choice(docs) for _ in docs]))
        for k, v in rr.items():
            if not math.isnan(v):
                boots[k].append(v)
    ci = {k: (sorted(v)[int(0.025 * len(v))], sorted(v)[int(0.975 * len(v)) - 1]) if v else (None, None)
          for k, v in boots.items()}
    dl = [r for r in gold if r["value_a"] is not None and r["value_b"] is not None]
    agree = sum(_close(r["value_a"], r["value_b"]) for r in dl) / len(dl) if dl else None
    t = total(docs) if docs else {}
    return {"documents": len(docs), "documents_in_gold": len(by_doc_gold), "values": t.get("gold", 0),
            "point": point, "ci95": ci, "counts": t, "labeller_agreement": agree,
            "extractors": sorted({latest[d]["extractor"] for d in docs}),
            "meets_target": len(docs) >= TARGET["documents"] and t.get("gold", 0) >= TARGET["values"]}


def evaluate(extractor_prefix: str = "gemini") -> dict | None:
    """Score the recorded runs of one extractor against curation/gold/gold.csv (None if no gold set yet)."""
    from curation.pipeline import RUNS
    if not GOLD.exists():
        return None
    runs = [json.loads(p.read_text()) for p in sorted(RUNS.glob("*.json"))]
    runs = [r for r in runs if r["extractor"].startswith(extractor_prefix)]
    return score(read_gold(), runs)


def template(run: dict) -> list[dict]:
    """Blank gold rows for one recorded run's tables (labellers fill value_a / value_b from the PDF, not the run)."""
    return [{"doc_sha256": run["doc"]["sha256"], "source_id": run["doc"]["source_id"], "page": u["page"],
             "quantity": q, "period": p, "unit": "", "value_a": "", "value_b": "", "value": "", "note": ""}
            for u in run["units"] for q in spec.QUESTIONS[u["table_ref"]]["quantities"]
            for p in (run["doc"]["fy"], spec.previous(run["doc"]["fy"]))]


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys
    ap = argparse.ArgumentParser(prog="python -m curation.gold")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("template", help="append blank rows for a recorded run's tables to gold.csv")
    t.add_argument("run", type=Path)
    s = sub.add_parser("score")
    s.add_argument("--extractor", default="gemini")
    a = ap.parse_args(argv)
    if a.cmd == "template":
        rows = template(json.loads(a.run.read_text()))
        new = not GOLD.exists()
        GOLD.parent.mkdir(parents=True, exist_ok=True)
        with open(GOLD, "a", newline="") as f:
            w = csv.DictWriter(f, FIELDS)
            if new:
                w.writeheader()
            w.writerows(rows)
        print(f"{len(rows)} blank rows -> {GOLD.relative_to(ROOT)}")
        return 0
    r = evaluate(a.extractor)
    if r is None:
        print("no gold set yet (curation/gold/gold.csv)")
        return 1
    json.dump(r, sys.stdout, indent=1, default=str)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
