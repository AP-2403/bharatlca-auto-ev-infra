"""Build an engine System straight from process templates (no database): same unit normalisation as
ingestion/templates_loader.py. Used by ETL self-checks and DB-free tests; the database path
(engine/from_db.py) stays the reference and is tested to give identical results."""
from __future__ import annotations

import csv
from pathlib import Path

from engine.lca import Exchange, Process, System
from integration import conflicts, units

CF_SEED = Path(__file__).resolve().parents[1] / "db" / "seed" / "cf_ipcc_ar6_gwp100.csv"


def load_cfs(path: Path = CF_SEED) -> dict[str, dict[str, float]]:
    cfs: dict[str, dict[str, float]] = {}
    with path.open() as f:
        for r in csv.DictReader(f):
            cfs.setdefault(r["impact_category_id"], {})[r["flow_id"]] = float(r["value"])
    return cfs


def system_from_templates(payloads: list[dict], cfs: dict[str, dict[str, float]] | None = None) -> System:
    flows: dict[str, dict] = {}
    for t in payloads:
        for f in t["flows"]:
            flows.setdefault(f["id"], f)
    processes, exchanges, n = [], [], 0
    for t in payloads:
        for p in t["processes"]:
            unit = flows[p["reference_flow_id"]]["unit"]
            processes.append(Process(id=p["id"], reference_flow=p["reference_flow_id"],
                                     reference_amount=units.convert(p["reference_amount"], p["reference_unit"], unit),
                                     is_synthetic=p.get("is_synthetic", False), state_code=p["state_code"],
                                     gapfill_level=int(p.get("gapfill_level", 1)), year=p.get("year")))
            for ex in p["exchanges"]:
                ex = conflicts.resolve(ex)   # conflicting sources: best value, spread into sigma (PDF §5)
                n += 1
                f = flows[ex["flow_id"]]
                exchanges.append(Exchange(
                    id=n, process_id=p["id"], flow_id=ex["flow_id"], direction=ex["direction"],
                    amount=units.convert(ex["amount"], ex["unit"], f["unit"]), kind=f["kind"],
                    provider_process_id=ex.get("provider_process_id"),
                    sigma_ln=conflicts.exchange_sigma(ex)))
    return System(processes, exchanges, cfs if cfs is not None else load_cfs())
