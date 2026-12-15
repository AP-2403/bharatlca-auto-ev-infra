"""Integration checks run on every incoming template (PDF §5, step 2 of adding a dataset).

Returns a list of CheckResult dicts matching `CheckResult` in contracts/api/openapi.yaml.
A submission may only be approved when every check passed (flags for the reviewer, integration/plausibility.py,
are the one exception, A-C-10).

Assumptions register:
  A-INT-06  Plausibility ranges of process values beyond aluminium smelting electricity (RANGES), per unit of
          product. Alumina per kg of primary aluminium 1.889-2.1 kg: the floor is the chemistry of Al2O3 to 2 Al
          (101.96 / 53.96), the ceiling allows about 10 % loss. Process CO2 of smelting 1.2-2.5 kg/kg: a carbon
          anode burnt to CO2 gives 1.22 kg/kg (3 x 44.01 / 4 x 26.98); the ceiling is twice that. Crude steel per
          kg of steel product 1.0-1.5 kg: mass conservation, and at most one third lost as scrap. CO2 per kg of
          crude steel 0.3-4.0 kg: half the lowest route value loaded from the Ministry of Steel 2024 report
          (0.6, scrap-based) up to the ceiling of the review range (A-N3-03). CO2 of vehicle assembly 50-1500 kg
          per vehicle: the review range (A-N3-03). CO2 per kWh of an electricity process 0-1.5 kg: the bound of
          the grid layer check. A value outside is a unit or transcription error until shown otherwise; a product
          with no range here is covered by the comparison with earlier values (A-C-11).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from integration import conflicts, gapfill, geo, units

CONTRACTS = Path(__file__).resolve().parent.parent / "contracts" / "templates"

# Plausibility ranges: (process reference flow, input flow) -> (low, high) in flow reference units
# per 1 unit of reference flow. Extend as WS-1 adds inventories; every entry needs a source.
RANGES: dict[tuple[str, str], tuple[float, float, str]] = {
    # PDF Fig. 2: aluminium smelting must fall within 12.5-16 kWh/kg (theoretical floor ~6.3)
    ("aluminium-primary-ingot", "electricity-medium-voltage"): (12.5, 16.0, "PDF Fig. 2"),
    # A-INT-06: bounds from chemistry, mass conservation and ranges already in the register
    ("aluminium-primary-ingot", "alumina"): (1.889, 2.1, "A-INT-06: Al2O3 to 2 Al needs at least 1.889 kg/kg"),
    ("aluminium-primary-ingot", "co2-fossil-air"): (1.2, 2.5, "A-INT-06: carbon anode, about 1.22 kg/kg by chemistry"),
    ("steel", "steel-crude"): (1.0, 1.5, "A-INT-06: a product cannot weigh more than the crude steel it is made of"),
    ("steel-crude", "co2-fossil-air"): (0.3, 4.0, "A-INT-06: half the lowest route of MoS 2024 to the A-N3-03 ceiling"),
    ("vehicle-assembly", "co2-fossil-air"): (50.0, 1500.0, "A-INT-06: A-N3-03, 0.05-1.5 t per vehicle"),
    ("electricity-medium-voltage", "co2-fossil-air"): (0.0, 1.5, "A-INT-06: the grid layer's bound, kg CO2 per kWh"),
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
                          known_processes: set[str] | None = None,
                          known_tiers: dict[str, int] | None = None) -> list[dict]:
    """Semantic checks for a process template. `known_*` describe what is already in the DB.

    The gap-filling checks (A-INT-04/05) use a source's tier from the source register and the database when the
    id is known there, and the template's own tier only for a new source: a template cannot give a known source
    a better tier (A-C-02)."""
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
    tiers = {s["id"]: s["tier"] for s in payload["sources"]} | conflicts._tiers() | dict(known_tiers or {})
    processes = set(known_processes or set()) | {p["id"] for p in payload["processes"]}

    for p in payload["processes"]:
        pid = p["id"]
        try:
            geo.normalise(p["state_code"])
        except geo.GeoError as e:
            results.append(_r("geography", False, f"process {pid}: {e}"))
        if (msg := gapfill.check(p, tiers)):
            results.append(_r("gapfill", False, msg))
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
            for c in ex.get("candidates", []):
                if c["provenance"]["source_id"] not in sources:
                    results.append(_r("provenance", False, f"{where}: candidate from unknown source "
                                                           f"{c['provenance']['source_id']}"))
            results += [_r("conflict", False, f"{where}: {m}") for m in conflicts.check(ex)]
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
        results.append(_r("semantic", True, "units, geography, references, ranges, conflicting sources and gap-filling levels OK"))
    return results


# Vehicle plausibility (lab energy per km), from ICCT ID-364 Table 7 test-cycle means (ICE 1.7-2.1 MJ/km,
# HEV 1.1-1.3, BEV 0.3-1.0) widened x0.5 / x2, converted with RED II LHVs (petrol 32 MJ/L, CNG 45.1 MJ/kg
# ~ 0.75 kg/m3 basis) -> a value outside means a unit or transcription error, not a bad car.
LAB_ENERGY_RANGES: dict[tuple[str, str], tuple[float, float]] = {
    ("petrol-E20", "L/km"): (0.85 / 32, 4.2 / 32), ("petrol-E20", "MJ/km"): (0.85, 4.2),
    ("strong-hybrid", "L/km"): (0.55 / 32, 2.6 / 32), ("strong-hybrid", "MJ/km"): (0.55, 2.6),
    ("CNG", "kg/km"): (0.85 / 45.1, 4.2 / 45.1), ("CNG", "MJ/km"): (0.85, 4.2),
    ("diesel", "L/km"): (0.85 / 36, 4.2 / 36), ("diesel", "MJ/km"): (0.85, 4.2),
    ("BEV", "kWh/km"): (0.15 / 3.6, 2.0 / 3.6),
}
MASS_BALANCE_TOL = 0.05     # BOM lines must add up to kerb mass within 5 % (PDF §4.5, check 1)


def check_bom_payload(payload: dict, known_flows: dict[str, str] | None = None,
                      known_sources: set[str] | None = None) -> list[dict]:
    """Semantic checks for a vehicle + BOM template; `known_*` describe what is already in the DB."""
    results = check_schema("bom", payload)
    if not all(r["passed"] for r in results):
        return results
    v, bom = payload["vehicle"], payload["bom"]
    flows, sources = known_flows or {}, known_sources or set()

    rng = LAB_ENERGY_RANGES.get((v["powertrain"], v["lab_energy_unit"]))
    if rng is None:
        results.append(_r("unit", False, f"vehicle {v['id']}: {v['lab_energy_unit']} is not valid for {v['powertrain']}"))
    else:
        ok = rng[0] <= v["lab_energy"] <= rng[1]
        results.append(_r("range", ok, f"vehicle {v['id']}: lab energy {v['lab_energy']:.4g} {v['lab_energy_unit']}, "
                                       f"expected {rng[0]:.3g}-{rng[1]:.3g}"))
    if v["powertrain"] in ("BEV", "strong-hybrid") and not v.get("battery_kwh"):
        results.append(_r("completeness", False, f"vehicle {v['id']}: battery_kwh required for {v['powertrain']}"))
    if v["provenance"]["source_id"] not in sources:
        results.append(_r("provenance", False, f"vehicle {v['id']}: unknown source {v['provenance']['source_id']}"))

    for i, b in enumerate(bom):
        where = f"bom line {i} ({b['component']}/{b['material_flow_id']})"
        if b["material_flow_id"] not in flows:
            results.append(_r("reference", False, f"{where}: unknown material flow"))
        elif flows[b["material_flow_id"]] != "kg":
            results.append(_r("unit", False, f"{where}: material flow must be in kg"))
        if b["provenance"]["source_id"] not in sources:
            results.append(_r("provenance", False, f"{where}: unknown source {b['provenance']['source_id']}"))
        if b["component"] == "battery-pack" and v["powertrain"] in ("BEV", "strong-hybrid") and not b.get("battery_id"):
            results.append(_r("completeness", False, f"{where}: battery-pack lines need a battery_id (Battery Pack Aadhaar)"))

    total = sum(b["mass_kg"] for b in bom)
    dev = total / v["kerb_mass_kg"] - 1
    results.append(_r("mass_balance", abs(dev) <= MASS_BALANCE_TOL,
                      f"BOM {total:.0f} kg vs kerb {v['kerb_mass_kg']:.0f} kg ({dev:+.1%}, tolerance {MASS_BALANCE_TOL:.0%})"))
    if all(r["passed"] for r in results):
        results.append(_r("semantic", True, "units, references, ranges and mass balance OK"))
    return results
