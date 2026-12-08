"""N3 verified AI curation, end to end (PDF Fig. 2): ingest -> extract -> check -> triangulate -> review queue.

Extraction is an offline batch job, never on the demo's critical path (PDF §6.2). Each run is recorded in
curation/runs/<run_id>.json with the page text sent, every raw model output, every check and the values the model
abstained on. A recorded run can be replayed without the PDF or the API key: the same outputs, with the checks re-run
live (the demo's "replayable run that shows its failed checks").

  python -m curation.pipeline run data/raw/brsr/X.pdf --source-id ID --entity "Company" --fy 2024-25 --output vehicle
         [--extractor gemini|rule] [--load]
  python -m curation.pipeline replay curation/runs/RUN.json [--load]
  python -m curation.pipeline batch curation/batch.csv [--extractor gemini|rule] [--load]
  python -m curation.pipeline recheck [--load]      re-run the current checks on every recorded run, in place
  python -m curation.pipeline list

--extractor gemini (default) also runs the rule parser on the same pages as the second extractor. Without a key, or
when the daily cap is reached, the rule parser takes over and the run record says so.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

from curation import checks as ck
from curation import extract as ex
from curation import spec

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "curation" / "runs"


def _values(raw: dict, unit: dict, doc: dict, extractor: str) -> list[dict]:
    out = []
    for v in raw["values"]:
        if v.get("value") is None:          # explicit abstention
            continue
        v = dict(v)
        v["period"] = spec.period(v.get("period"), doc.get("fy")) or v.get("period")
        v.update(page=unit["page"], table_ref=unit["table_ref"], extractor=extractor,
                 model_version=raw.get("model_version"), source_id=doc["source_id"], entity=doc["entity"],
                 doc_sha256=doc["sha256"], doc_fy=doc["fy"], publisher=doc.get("publisher") or doc["entity"])
        if spec.QUANTITIES.get(v.get("quantity"), {}).get("per_output") and not v.get("output"):
            v["output"] = doc.get("output")
        out.append(v)
    return out


def _others(entity: str, sha: str) -> list[dict]:
    """Values for the same entity from other documents' recorded runs (triangulation across sources)."""
    out = []
    for p in sorted(RUNS.glob("*.json")) if RUNS.exists() else []:
        run = json.loads(p.read_text())
        if run["doc"]["entity"] == entity and run["doc"]["sha256"] != sha:
            out += [i for i in run["items"] if not ck.hard_failures(i["checks"])]
    return out


def process(doc: dict, units: list[dict], primary, second=None, others: list[dict] | None = None) -> dict:
    """Extract every unit with `primary` (and `second`), check, balance, compare, triangulate."""
    calls, items, sec_items, notes = [], [], [], []
    status = "complete"
    for u in units:
        try:
            raw = primary.extract(u, doc)
        except ex.QuotaExhausted as e:
            notes.append(str(e))
            status = "incomplete"
            break
        calls.append({"page": u["page"], "table_ref": u["table_ref"], "values": raw["values"],
                      "model_version": raw.get("model_version"), "cached": raw.get("cached", False)})
        items += _values(raw, u, doc, primary.name)
        if second is not None:
            sec_items += _values(second.extract(u, doc), u, doc, second.name)
    text = {(u["page"], u["table_ref"]): u["text"] for u in units}
    for it in items:
        it["checks"] = ck.check_value(it, text[(it["page"], it["table_ref"])])
    # one value per (quantity, period): the first page that gives it; a different value elsewhere is kept as its own
    # item (conflicting sources are shown side by side, never silently dropped)
    seen: dict[tuple, dict] = {}
    kept = []
    for it in items:
        k = (it["quantity"], it["period"])
        if k in seen and seen[k]["value"] == it["value"]:
            continue
        seen.setdefault(k, it)
        kept.append(it)
    items = kept
    ck.balance(items)
    if sec_items:
        ck.agreement(items, sec_items, second.name)
    ck.triangulate(items, others or [])
    expected = {(q, p) for u in units for q in spec.QUESTIONS[u["table_ref"]]["quantities"]
                for p in (doc["fy"], spec.previous(doc["fy"]))}
    abstained = sorted(expected - {(i["quantity"], i["period"]) for i in items})
    return {"status": status, "notes": notes, "calls": calls, "items": items,
            "abstained": [{"quantity": q, "period": p} for q, p in abstained],
            "second": [{k: s[k] for k in ("quantity", "period", "value", "unit", "page")} for s in sec_items],
            "summary": {"units": len(units), "calls": len(calls), "values": len(items),
                        "hard_failed": sum(bool(ck.hard_failures(i["checks"])) for i in items),
                        "flagged": sum(bool(ck.flags(i["checks"])) and not ck.hard_failures(i["checks"])
                                       for i in items),
                        "clean": sum(not ck.hard_failures(i["checks"]) and not ck.flags(i["checks"]) for i in items),
                        "abstained": len(abstained)}}


def run(pdf: Path, source_id: str, entity: str, fy: str, output: str | None, extractor: str = "gemini",
        gemini: ex.GeminiExtractor | None = None, save: bool = True) -> dict:
    pdf = Path(pdf)
    fy = spec.period(fy) or fy
    doc = {"path": str(pdf.relative_to(ROOT)) if pdf.is_absolute() and ROOT in pdf.parents else str(pdf),
           "sha256": ex.sha256_file(pdf), "source_id": source_id, "entity": entity, "fy": fy, "output": output}
    pages = ex.page_texts(pdf)
    units = ex.select_units(pages)
    rule = ex.RuleExtractor()
    notes = []
    if extractor == "gemini":
        g = gemini or ex.GeminiExtractor()
        if g.available:
            primary, second = g, rule
        else:
            notes.append("fallback: GEMINI_API_KEY not set, rule parser used (A-N3-04)")
            primary, second = rule, None
    else:
        primary, second = rule, None
    res = process(doc, units, primary, second, _others(entity, doc["sha256"]))
    res["notes"] = notes + res["notes"]
    now = dt.datetime.now(dt.UTC)
    rec = {"run_id": f"{now:%Y%m%dT%H%M%S}-{source_id}-{primary.name.split(':')[0]}", "at": now.isoformat(),
           "extractor": primary.name, "second_extractor": second.name if second else None,
           "model_version": next((c["model_version"] for c in res["calls"] if c.get("model_version")), None),
           "prompt_version": spec.PROMPT_VERSION, "doc": doc | {"pages": len(pages)},
           "units": units} | res
    if save:
        RUNS.mkdir(parents=True, exist_ok=True)
        (RUNS / f"{rec['run_id']}.json").write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
    return rec


def replay(rec: dict) -> dict:
    """Same recorded outputs, checks re-run now (no PDF, no key, no API call)."""
    res = process(rec["doc"], rec["units"], ex.ReplayExtractor(rec),
                  ex.RuleExtractor() if rec.get("second_extractor") else None,
                  _others(rec["doc"]["entity"], rec["doc"]["sha256"]))
    return rec | res | {"replayed_at": dt.datetime.now(dt.UTC).isoformat()}


def recheck(path: Path) -> dict:
    """Replay a recorded run and save it in place: same extracted values, checks of the current code. The recorded
    model outputs ('calls') are never changed."""
    rec = json.loads(path.read_text())
    new = replay(rec)
    rec.update({k: new[k] for k in ("items", "abstained", "summary", "second")} | {"rechecked_at": new["replayed_at"]})
    path.write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
    return rec


def runs() -> list[dict]:
    out = []
    for p in sorted(RUNS.glob("*.json"), reverse=True) if RUNS.exists() else []:
        rec = json.loads(p.read_text())
        out.append({k: rec.get(k) for k in ("run_id", "at", "extractor", "second_extractor", "model_version",
                                             "prompt_version", "status", "notes", "summary", "abstained")}
                   | {"source_id": rec["doc"]["source_id"], "entity": rec["doc"]["entity"], "fy": rec["doc"]["fy"],
                      "doc_sha256": rec["doc"]["sha256"],
                      "items": [{k: i.get(k) for k in ("quantity", "period", "value", "unit", "output", "page",
                                                      "table_ref", "quoted_span", "checks", "second_value")}
                                for i in rec["items"]]})
    return out


def log_lines(rec: dict) -> list[str]:
    s = rec["summary"]
    L = [f"{rec['run_id']}: {rec['doc']['entity']} FY {rec['doc']['fy']}, {rec['extractor']}"
         + (f" ({rec['model_version']})" if rec.get("model_version") else "")
         + (f" + {rec['second_extractor']}" if rec.get("second_extractor") else ""),
         (f"  {s['units']} tables on {len({u['page'] for u in rec['units']})} pages of {rec['doc'].get('pages', '?')}; "
         f"{s['values']} values: {s['clean']} clean, {s['flagged']} flagged, {s['hard_failed']} failed; "
         f"{s['abstained']} abstained")]
    L += [f"  note: {n}" for n in rec.get("notes", [])]
    for i in rec["items"]:
        bad = [c for c in i["checks"] if not c["passed"]]
        mark = "FAIL" if ck.hard_failures(i["checks"]) else ("FLAG" if bad else "ok  ")
        L.append(f"  {mark} {i['quantity']:<26} {i['period']} {i['value']:>14,.4g} {i.get('unit', '')!s:<18} "
                 f"p.{i['page']}" + "".join(f"\n         {c['check']}: {c['message']}" for c in bad))
    L += [f"  ABST {a['quantity']:<26} {a['period']}" for a in rec.get("abstained", [])]
    return L


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m curation.pipeline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("run")
    a.add_argument("pdf", type=Path)
    a.add_argument("--source-id", required=True)
    a.add_argument("--entity", required=True)
    a.add_argument("--fy", required=True, help="the report's financial year, e.g. 2024-25")
    a.add_argument("--output", help="physical output of the intensities, e.g. vehicle, 't crude steel'")
    a.add_argument("--extractor", choices=["gemini", "rule"], default="gemini")
    a.add_argument("--load", action="store_true", help="put the values in the review queue")
    b = sub.add_parser("replay")
    b.add_argument("run", type=Path)
    b.add_argument("--load", action="store_true")
    c = sub.add_parser("batch", help="one run per row of a CSV: path, source_id, entity, fy, output")
    c.add_argument("csv", type=Path)
    c.add_argument("--extractor", choices=["gemini", "rule"], default="gemini")
    c.add_argument("--load", action="store_true")
    d = sub.add_parser("recheck", help="re-run today's checks on every recorded run (no PDF, no API call) and save")
    d.add_argument("--load", action="store_true", help="also update the checks of the runs' pending queue items")
    sub.add_parser("list")
    args = ap.parse_args(argv)
    if args.cmd == "batch":
        import csv
        with open(args.csv, newline="") as f:
            todo = list(csv.DictReader(f))
        for i, r in enumerate(todo, 1):
            print(f"[{i}/{len(todo)}] {r['entity']}", flush=True)
            try:
                rec = run(ROOT / r["path"], r["source_id"], r["entity"], r["fy"], r["output"] or None, args.extractor)
            except ex.QuotaExhausted as e:
                print(f"  stopped: {e}")
                return 2
            except Exception as e:      # noqa: BLE001 (one bad report must not stop the batch)
                print(f"  ERROR {type(e).__name__}: {e}", flush=True)
                continue
            print("\n".join(log_lines(rec)[:3]), flush=True)
            if args.load:
                from curation import queue
                from db.connect import connect
                with connect() as conn:
                    print(f"  -> review queue: {queue.load(conn, rec)} values", flush=True)
        return 0
    if args.cmd == "recheck":
        for p in sorted(RUNS.glob("*.json")):
            rec = recheck(p)
            print(log_lines(rec)[1].strip() + f"  <- {rec['run_id']}", flush=True)
            if args.load:
                from curation import queue
                from db.connect import connect
                with connect() as conn:
                    print(f"  -> review queue: {queue.refresh(conn, rec)} items re-checked", flush=True)
        return 0
    if args.cmd == "list":
        for r in runs():
            print(f"{r['run_id']}: {r['entity']} FY {r['fy']} {r['summary']}")
        return 0
    if args.cmd == "run":
        rec = run(args.pdf, args.source_id, args.entity, args.fy, args.output, args.extractor)
    else:
        rec = replay(json.loads(args.run.read_text()))
    print("\n".join(log_lines(rec)))
    if args.load:
        from curation import queue
        from db.connect import connect
        with connect() as conn:
            n = queue.load(conn, rec)
        print(f"-> review queue: {n} values")
    return 0


if __name__ == "__main__":
    sys.exit(main())
