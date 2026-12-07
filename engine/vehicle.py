"""Vehicle production (cradle-to-gate) from a BOM: materials + Li-ion cell manufacturing + assembly (PDF §4.3, CS-A).

The system is linear, so a vehicle needs no process of its own: its production impact is the solution for the demand
vector  {material producer: kg of every BOM line} + {cell manufacturing: kWh} + {vehicle assembly: 1 item},
and component contributions are the same solve per component. Producers are looked up by flow (one each), so the
same function serves the database path (engine/from_db.py) and the in-memory path (engine/from_templates.py).
"""
from __future__ import annotations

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
