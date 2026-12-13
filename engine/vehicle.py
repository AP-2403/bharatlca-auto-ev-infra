"""Vehicle production (cradle-to-gate) from a BOM: materials + Li-ion cell manufacturing + assembly (PDF §4.3, CS-A).

The system is linear, so a vehicle needs no process of its own: its production impact is the solution for the demand
vector  {material producer: kg of every BOM line} + {cell manufacturing: kWh} + {vehicle assembly: 1 item},
and component contributions are the same solve per component. Producers are looked up by flow (one each), so the
same function serves the database path (engine/from_db.py) and the in-memory path (engine/from_templates.py).

Build-your-own vehicle (Assess view, `bom_overrides` in the API contract): `build` returns a modified copy of a
vehicle template that runs through the same life cycle as the catalogue cars.

Assumptions register:
  A-V-14  An override sets the total mass of one material in one component. Existing lines of that component and
          material are scaled to it (0 removes them); a pair the car does not have becomes a new line of origin
          'unknown'. Lines not overridden stay as they are, including cut-off lines (A-M-18). Cathode materials
          go only in the battery pack, and a built car has one cathode chemistry: battery recycling
          (A-N7-17) and end-of-life (A-N7-05) read the chemistry from the single cathode material, so a mixed
          pack is rejected rather than credited as if all of it were the first chemistry.
  A-V-15  Kerb mass changes by the bill-of-materials mass change, so the bill of materials still equals kerb
          mass (A-V-07).
  A-V-16  Lab energy use scales with the mass change through the GREET 2025 mass elasticity of A-CSC-03,
          linearly in (mass change / kerb mass), with battery capacity, powertrain and test cycle unchanged.
          Allowed only up to +/-30 % of kerb mass: GREET's lightweight car is 17-20 % lighter, so beyond that
          the elasticity is an extrapolation.
  A-V-17  Assembly (plant-level energy per car), the N5 spend (ex-showroom price) and the A/C refrigerant stay
          those of the base car. Every term that the model computes from the bill of materials follows the new
          one: material production, replaced parts, recycled content, road/rail logistics by mass (not an OEM's
          own per-car disclosure, A-L-01) and the Circular Footprint Formula metal credits (not the fixed cut-off
          end-of-life terms).
"""
from __future__ import annotations

import copy
import math

from engine.lca import System

ASSEMBLY_FLOW = "vehicle-assembly"
CELL_FLOW = {"BEV": "li-ion-cells-bev", "strong-hybrid": "li-ion-cells-hev"}
CUT_OFF = {"other"}                      # A-M-18


def producers(system: System) -> dict[str, str]:
    """{flow: process id} for flows with exactly one producer in the system."""
    out: dict[str, list[str]] = {}
    for p in system.processes:
        out.setdefault(p.reference_flow, []).append(p.id)
    return {f: ps[0] for f, ps in out.items() if len(ps) == 1}


def demand_by_component(vehicle: dict, bom: list[dict], prod: dict[str, str],
                        assembly_process: str | None = None) -> dict[str, dict[str, float]]:
    """{component (+ 'cells', 'assembly'): {process id: amount}}. Cut-off flows are skipped."""
    out: dict[str, dict[str, float]] = {}
    for ln in bom:
        f = ln["material_flow_id"]
        if f in CUT_OFF:
            continue
        if f not in prod:
            raise KeyError(f"no unique producer for BOM flow {f!r}")
        d = out.setdefault(ln["component"], {})
        d[prod[f]] = d.get(prod[f], 0.0) + ln["mass_kg"]
    cell = CELL_FLOW.get(vehicle["powertrain"])
    if cell:
        if not vehicle.get("battery_kwh"):
            raise ValueError(f"{vehicle['id']}: battery_kwh required for {vehicle['powertrain']}")
        out["cells"] = {prod[cell]: float(vehicle["battery_kwh"])}
    out["assembly"] = {assembly_process or prod[ASSEMBLY_FLOW]: 1.0}
    return out


def production(system: System, vehicle: dict, bom: list[dict], category: str = "gwp100",
               assembly_process: str | None = None) -> dict:
    """{'total': x, 'by_component': {component: x}, 'demand': {process: amount}} per vehicle, category units."""
    prod = producers(system)
    parts = demand_by_component(vehicle, bom, prod, assembly_process)
    by_comp = {c: system.solve(d).score(category) for c, d in parts.items()}
    total_demand: dict[str, float] = {}
    for d in parts.values():
        for p, a in d.items():
            total_demand[p] = total_demand.get(p, 0.0) + a
    res = system.solve(total_demand)
    return {"total": res.score(category), "by_component": by_comp, "demand": total_demand}


MAX_MASS_CHANGE = 0.30                   # A-V-16
MAX_OVERRIDES = 100
OVERRIDE_PROVENANCE = {"source_id": "user-override", "quoted_span": "Assess build-your-own override (A-V-14)"}


def build(template: dict, overrides: list[dict], materials: set[str], components: set[str],
          elasticity: float) -> tuple[dict, dict]:
    """Apply `overrides` ({component, material, mass_kg}) to a copy of a vehicle template (A-V-14..17).

    materials   flows a line may use (kg materials with one producer); components: the BOM component enum.
    Returns (new template, summary for the API response). Raises ValueError on an invalid override.
    """
    if not isinstance(overrides, list) or not overrides:
        raise ValueError("bom_overrides must be a non-empty list")
    if len(overrides) > MAX_OVERRIDES:
        raise ValueError(f"bom_overrides: at most {MAX_OVERRIDES} items")
    seen: set[tuple[str, str]] = set()
    for i, o in enumerate(overrides):
        if not isinstance(o, dict) or not {"component", "material", "mass_kg"} <= o.keys():
            raise ValueError(f"bom_overrides[{i}]: component, material and mass_kg are required")
        comp, mat, m = o["component"], o["material"], o["mass_kg"]
        if comp not in components:
            raise ValueError(f"bom_overrides[{i}]: unknown component {comp!r}; one of {sorted(components)}")
        if mat not in materials:
            raise ValueError(f"bom_overrides[{i}]: {mat!r} is not a material in the database")
        if isinstance(m, bool) or not isinstance(m, (int, float)) or not math.isfinite(m) or m < 0:
            raise ValueError(f"bom_overrides[{i}]: mass_kg must be a number >= 0")
        if mat.startswith("cathode-") and comp != "battery-pack":
            raise ValueError(f"bom_overrides[{i}]: cathode materials go only in battery-pack (A-V-14)")
        if (comp, mat) in seen:
            raise ValueError(f"bom_overrides[{i}]: {comp} / {mat} is given twice")
        seen.add((comp, mat))

    t = copy.deepcopy(template)
    veh, bom = t["vehicle"], t["bom"]
    before = sum(ln["mass_kg"] for ln in bom)
    changes = []
    for o in overrides:
        comp, mat, m = o["component"], o["material"], float(o["mass_kg"])
        lines = [ln for ln in bom if ln["component"] == comp and ln["material_flow_id"] == mat]
        old = sum(ln["mass_kg"] for ln in lines)
        if lines and old > 0:
            for ln in lines:
                ln["mass_kg"] *= m / old
        elif lines:                                           # existing zero-mass lines: put it all on the first
            lines[0]["mass_kg"] = m
        elif m > 0:
            bom.append({"component": comp, "material_flow_id": mat, "mass_kg": m, "origin": "unknown",
                        "provenance": dict(OVERRIDE_PROVENANCE)})
        changes.append({"component": comp, "material": mat, "base_mass_kg": old, "mass_kg": m})
    t["bom"] = [ln for ln in bom if ln["mass_kg"] > 0]
    cathodes = sorted({ln["material_flow_id"] for ln in t["bom"] if ln["material_flow_id"].startswith("cathode-")})
    if len(cathodes) > 1:
        raise ValueError(f"bom_overrides leave {' and '.join(cathodes)} in the car; a battery has one cathode "
                         "chemistry (A-V-14): set the other to 0 to swap chemistry")

    dm = sum(ln["mass_kg"] for ln in t["bom"]) - before
    kerb = float(veh["kerb_mass_kg"])
    if abs(dm) > MAX_MASS_CHANGE * kerb:
        raise ValueError(f"bom_overrides change the mass by {dm:+.0f} kg ({dm / kerb:+.0%} of kerb mass); "
                         f"at most +/-{MAX_MASS_CHANGE:.0%} is allowed (A-V-16)")
    factor = 1.0 + elasticity * dm / kerb
    veh["kerb_mass_kg"] = kerb + dm                                                     # A-V-15
    veh["lab_energy"] = float(veh["lab_energy"]) * factor                               # A-V-16
    summary = {"base_vehicle_id": veh["id"], "base_kerb_mass_kg": kerb, "kerb_mass_kg": veh["kerb_mass_kg"],
               "mass_change_kg": dm, "base_lab_energy": float(template["vehicle"]["lab_energy"]),
               "lab_energy": veh["lab_energy"], "lab_energy_unit": veh["lab_energy_unit"],
               "mass_elasticity": elasticity, "changes": changes}
    return t, summary
