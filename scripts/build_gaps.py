"""Build the N4 data-gap rankings once, outside the API (A-G-08 in api/service.py).

    python -m scripts.build_gaps                    # both case studies -> data/processed/gaps_CS-A.json, gaps_CS-B.json
    python -m scripts.build_gaps --case CS-B        # one case study
    python -m scripts.build_gaps --out /tmp/gaps    # another folder (the hosted copy, $BHARATLCA_GAPS_DIR)

Each case runs Morris screening and Sobol indices (engine/sensitivity.py): minutes of work and more than a gigabyte
of memory, which is why the API reads the result instead. A file is written whole and then renamed into place, so
the API never reads half a file. The admin's Maintenance action "Reload the calculator data" starts this script in
its own process.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gc
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = ("CS-A", "CS-B")


def build(case: str) -> dict:
    from engine import sensitivity
    t0 = time.monotonic()
    res = sensitivity.cs_a_gaps() if case == "CS-A" else sensitivity.cs_b_gaps()
    return {"case_study": case,
            "built_at": dt.datetime.now(dt.UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "seconds": round(time.monotonic() - t0, 1), "n_params": res["n_params"], "groups": res["groups"],
            "ranking": res["ranking"]}


def write(record: dict, out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    final = out / f"gaps_{record['case_study']}.json"
    tmp = final.with_suffix(f".json.tmp{os.getpid()}")
    tmp.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n")
    os.replace(tmp, final)
    return final


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scripts.build_gaps")
    ap.add_argument("--case", choices=[*CASES, "all"], default="all")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "processed")
    args = ap.parse_args(argv)
    for case in CASES if args.case == "all" else (args.case,):
        rec = build(case)
        path = write(rec, args.out)
        print(f"{case}: {len(rec['ranking'])} gaps in {rec['seconds']} s -> {path}", flush=True)
        gc.collect()
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
