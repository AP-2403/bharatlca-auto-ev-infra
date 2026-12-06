"""Integration checks run on every incoming template (PDF §5, step 2 of adding a dataset).

Returns a list of CheckResult dicts matching `CheckResult` in contracts/api/openapi.yaml.
A submission may only be approved when every check passed.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from integration import geo, units

CONTRACTS = Path(__file__).resolve().parent.parent / "contracts" / "templates"

# Plausibility ranges: (process reference flow, input flow) -> (low, high) in flow reference units
# per 1 unit of reference flow. Extend as WS-1 adds inventories; every entry needs a source.
RANGES: dict[tuple[str, str], tuple[float, float, str]] = {
    # PDF Fig. 2: aluminium smelting must fall within 12.5-16 kWh/kg (theoretical floor ~6.3)
    ("aluminium-primary-ingot", "electricity-medium-voltage"): (12.5, 16.0, "PDF Fig. 2"),
}


def _registry() -> Registry:
    resources = []
    for p in CONTRACTS.glob("*.schema.json"):
        doc = json.loads(p.read_text())
        res = Resource.from_contents(doc)
        resources.append((doc["$id"], res))
        resources.append((p.name, res))
    return Registry().with_resources(resources)


def _schema(kind: str) -> dict:
    return json.loads((CONTRACTS / f"{kind}.schema.json").read_text())


def _r(check: str, passed: bool, message: str = "") -> dict[str, Any]:
    return {"check": check, "passed": passed, "message": message}


def check_schema(kind: str, payload: dict) -> list[dict]:
    v = Draft202012Validator(_schema(kind), registry=_registry())
    errors = sorted(v.iter_errors(payload), key=lambda e: list(e.path))
    if not errors:
        return [_r("schema", True)]
    return [_r("schema", False, f"{'/'.join(map(str, e.path)) or '(root)'}: {e.message}") for e in errors]


def check_process_payload(payload: dict, known_flows: dict[str, str] | None = None,
                          known_sources: set[str] | None = None,
                          known_processes: set[str] | None = None) -> list[dict]:
    """Semantic checks for a process template. `known_*` describe what is already in the DB."""
    results = check_schema("process", payload)
    if not all(r["passed"] for r in results):
        return results

    flows = dict(known_flows or {})
    for f in payload["flows"]:
        try:
            units.check_reference_unit(f["unit"])
            flows[f["id"]] = f["unit"]
        except units.UnitError as e:
            results.append(_r("unit", False, f"flow {f['id']}: {e}"))
    sources = set(known_sources or set()) | {s["id"] for s in payload["sources"]}
    processes = set(known_processes or set()) | {p["id"] for p in payload["processes"]}

    for p in payload["processes"]:
        pid = p["id"]
        try:
            geo.normalise(p["state_code"])
        except geo.GeoError as e:
            results.append(_r("geography", False, f"process {pid}: {e}"))
        if p["reference_flow_id"] not in flows:
            results.append(_r("reference", False, f"process {pid}: unknown reference flow {p['reference_flow_id']}"))
            continue
        try:
            ref_amount = units.convert(p["reference_amount"], p["reference_unit"], flows[p["reference_flow_id"]])
        except units.UnitError as e:
            results.append(_r("unit", False, f"process {pid} reference: {e}"))
            continue

        for i, ex in enumerate(p["exchanges"]):
            where = f"process {pid} exchange {i} ({ex['flow_id']})"
            if ex["flow_id"] not in flows:
                results.append(_r("reference", False, f"{where}: unknown flow"))
                continue
            if ex["provenance"]["source_id"] not in sources:
                results.append(_r("provenance", False, f"{where}: unknown source {ex['provenance']['source_id']}"))
            prov_proc = ex.get("provider_process_id")
            if prov_proc and prov_proc not in processes:
                results.append(_r("reference", False, f"{where}: unknown provider process {prov_proc}"))
            try:
                amount = units.convert(ex["amount"], ex["unit"], flows[ex["flow_id"]])
            except units.UnitError as e:
                results.append(_r("unit", False, f"{where}: {e}"))
                continue
            rng = RANGES.get((p["reference_flow_id"], ex["flow_id"]))
            if rng:
                lo, hi, why = rng
                per_ref = amount / ref_amount
                ok = lo <= per_ref <= hi
                results.append(_r("range", ok, f"{where}: {per_ref:.4g} per unit, expected {lo}-{hi} ({why})"))

    if all(r["passed"] for r in results):
        results.append(_r("semantic", True, "units, geography, references and ranges OK"))
    return results
