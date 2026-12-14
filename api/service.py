"""Computation behind the Assess / Compare / grid endpoints (contracts/api/openapi.yaml).

The engine runs on the released templates in memory (engine/from_templates.py); the Postgres path gives identical
results (tests/test_vehicle_production.py, test_catalogue.py). Every number is a contract `Distribution`: by default the
summary of n_runs = 1000 Monte Carlo runs (PDF §4.4, engine/uncertainty.py) with a shared seed, so alternatives
use common random numbers; with uncertainty off it is the deterministic value with n = 1 and p5 = median = p95.
Hotspot (Sankey) links stay deterministic: they rank processes, they are not results with intervals.

Data-quality badge (contract DQBadge): contribution-weighted mean pedigree over the processes of the LCI
(production, maintenance, battery replacement) and the fuel pathway rows (fuels/pathways.csv); proxy_share = share
from gap-filling level >= 4 (international proxy). The BEV use stage carries the grid pedigree (A-N1-15,
engine/scenario.grid_dq).

Assumptions:
  A-G-08  The N4 data-gap rankings (CS-A and CS-B, engine/sensitivity.py) are computed ahead of time by
          scripts/build_gaps.py into data/processed/gaps_CS-A.json and gaps_CS-B.json, and the API only reads those
          files: the Morris and Sobol runs take minutes and more than a gigabyte of memory, which must never happen
          inside a request. The admin's Maintenance action "Reload the calculator data" (refresh-engine) rebuilds
          them in a separate process (to $BHARATLCA_GAPS_DIR when set, as on the hosted copy, else
          data/processed); the old ranking is served until the new one is written. A new release therefore
          reaches the ranking when an admin runs that action, or with the next build.
  A-DEP-11  A comparison (POST /compare, and POST /insights, which is built on it) is computed once for requests
          with the same body that arrive together or within 2 minutes (BHARATLCA_RESULT_REUSE_S, default 120;
          0 under pytest), on the same calculator data: the Compare page sends both with one body. The result is
          the same seeded Monte Carlo either way, so reuse changes no number. Heavy values shared by every
          request (the model, the LCI systems, the sampled intensities) are built once even when several first
          requests ask at the same time (engine/memo.py).
"""
from __future__ import annotations

import copy
import json
import logging
import os
import subprocess
import sys
import threading
from functools import lru_cache
from pathlib import Path

import numpy as np

from engine import battery, eol, logistics, recycled
from engine import scenario as scn
from engine import uncertainty as unc
from engine.from_templates import system_from_templates
from engine.lca import summarise
from engine.lifecycle import PT_CLASS, annual_use, battery_demand
from engine.memo import shared_cache
from engine.vehicle import CUT_OFF, build, demand_by_component, producers
from ingestion.etl import greet_car
from integration import conflicts, gapfill
from validation import cs_a_production as csp

log = logging.getLogger("bharatlca.service")
GREET_PT = {"ICE": "ICEV", "HEV": "HEV", "BEV": "EV"}
BATTERY = {"battery-pack", "cells"}


class NotFound(KeyError):
    pass


class NotReady(RuntimeError):
    """A precomputed result is not there yet (503)."""


@shared_cache                       # single flight: concurrent first requests build the model once
def _model():
    payloads = csp.templates()
    system = system_from_templates(payloads)
    meta = {}
    for t in payloads:
        for p in t["processes"]:
            peds = [conflicts.dqi_mean(conflicts.resolve(e)["pedigree"]) for e in p["exchanges"] if e.get("pedigree")]
            meta[p["id"]] = {"dqi": float(np.mean(peds)) if peds else None, "gapfill": int(p.get("gapfill_level", 1)),
                             "synthetic": bool(p.get("is_synthetic", False))}
    vehicles = {v["vehicle"]["id"]: v for v in csp.vehicles() + other_vehicles()}
    return system, meta, vehicles


@shared_cache
def _materials() -> dict[str, dict]:
    """Materials a built vehicle may use (A-V-14): kg flows with one producer that a CS-A or e-3W bill of materials
    uses, plus finished materials no process consumes (e.g. GFRP, ABS). Intermediates such as alumina or ingot are not
    offered: a car is not built from them. Cleared with the model when data is released (refresh_engine)."""
    system, _, vehicles = _model()
    prod = producers(system)
    flows = {f["id"]: f for t in csp.templates() for f in t["flows"]}
    consumed = {e.flow_id for e in system.exchanges if e.kind == "technosphere" and e.direction == "input"}
    in_bom = {ln["material_flow_id"] for v in vehicles.values() for ln in v["bom"]}
    return {fid: {"id": fid, "name": f["name"], "in_bom": fid in in_bom}
            for fid, f in sorted(flows.items())
            if f["kind"] == "technosphere" and f["unit"] == "kg" and fid in prod and fid not in CUT_OFF
            and (fid in in_bom or fid not in consumed)}


def materials() -> list[dict]:
    """GET /materials: the materials a built vehicle may use, those already in a bill of materials first."""
    return sorted(_materials().values(), key=lambda m: (not m["in_bom"], m["name"].lower()))


@lru_cache
def _components() -> frozenset[str]:
    """The component names of the frozen BOM template (contracts/templates/bom.schema.json)."""
    path = Path(__file__).resolve().parents[1] / "contracts" / "templates" / "bom.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    return frozenset(schema["properties"]["bom"]["items"]["properties"]["component"]["enum"])


def built_vehicle(vehicle_id: str, overrides: list[dict]) -> tuple[dict, dict]:
    """Build-your-own vehicle: the catalogue car with `overrides` applied (engine/vehicle.build, A-V-14..17).
    Nothing is stored: the copy lives for one request."""
    from validation.cs_c_body import PT_GREET, elasticity
    base = _vehicle(vehicle_id)
    return build(base, overrides, set(_materials()), set(_components()),
                 elasticity(PT_GREET[base["vehicle"]["powertrain"]]))


def other_vehicles() -> list[dict]:
    """Vehicles outside CS-A with their own 'profile': the e-3W case (data/templates/vehicles_e3w/)."""
    import json
    return [json.loads(p.read_text()) for p in sorted((csp.TEMPLATES / "vehicles_e3w").glob("*.json"))]


def case_of(v: dict) -> str:
    return (v["vehicle"].get("profile") or {}).get("case", "CS-A")


def with_defaults(vehicle_id: str, scenario: dict) -> dict:
    """The vehicle's own scenario defaults (e-3W: 8 years / 280,000 km, real-world factor 1), under the user's."""
    prof = _vehicle(vehicle_id)["vehicle"].get("profile") or {}
    return dict(prof.get("scenario_defaults") or {}) | dict(scenario)


def _vehicle(vehicle_id: str) -> dict:
    v = _model()[2].get(vehicle_id)
    if v is None:
        raise NotFound("That vehicle was not found. Choose one from the list.")
    return v


def _synthetic(veh: dict) -> bool:
    """A vehicle whose BOM template says it is made-up test data (is_synthetic): badged wherever it is shown."""
    return bool(veh.get("is_synthetic", False))


def _mark_synthetic(dq: dict | None) -> dict | None:
    return None if dq is None else dq | {"synthetic": True}


def vehicles(case: str = "CS-A") -> list[dict]:
    """The vehicles of one case study (CS-A by default; 'e-3W'; 'all')."""
    return [{"id": k, "name": v["vehicle"]["name"], "segment": v["vehicle"]["segment"],
             "powertrain": v["vehicle"]["powertrain"], "synthetic": _synthetic(v["vehicle"]), "case": case_of(v)}
            for k, v in sorted(_model()[2].items()) if case in ("all", case_of(v))]


def vehicle(vehicle_id: str) -> dict:
    v = _vehicle(vehicle_id)
    veh = v["vehicle"]
    return {"id": veh["id"], "name": veh["name"], "segment": veh["segment"], "powertrain": veh["powertrain"],
            "synthetic": _synthetic(veh), "kerb_mass_kg": veh["kerb_mass_kg"], "lab_energy": veh["lab_energy"],
            "lab_energy_unit": veh["lab_energy_unit"], "lab_cycle": veh["lab_cycle"],
            "battery_kwh": veh.get("battery_kwh"),
            "bom": [{"component": b["component"], "material": b["material_flow_id"], "mass_kg": b["mass_kg"],
                     "origin": b.get("origin", "unknown"), "battery_id": b.get("battery_id")} for b in v["bom"]]}


def _dq(contrib: dict[str, float]) -> dict | None:
    """DQBadge from {process id: kg CO2e}."""
    meta = _model()[1]
    # PDF §5: a flagged ML estimate (gap-filling level 5) never enters a headline result -> 422
    gapfill.headline_guard({p: m["gapfill"] for p, m in meta.items()}, (p for p, x in contrib.items() if x))
    w = {p: abs(x) for p, x in contrib.items() if x and meta.get(p, {}).get("dqi") is not None}
    tot = sum(w.values())
    if not tot:
        return None
    return {"mean_dqi": sum(meta[p]["dqi"] * x for p, x in w.items()) / tot,
            "proxy_share": sum(x for p, x in w.items() if meta[p]["gapfill"] >= 4) / tot,
            "synthetic": any(meta[p]["synthetic"] for p in w),
            "gapfill_max": max(meta[p]["gapfill"] for p in w)}


@lru_cache(maxsize=32)                  # bounded: one entry per powertrain in practice
def _fuel_dq(powertrain: str) -> dict | None:
    from fuels.e20 import pathways
    df = pathways()
    rows = {"petrol-E20": ["petrol"], "strong-hybrid": ["petrol"], "diesel": ["diesel"],
            "CNG": ["cng_domestic", "cng_lng", "cng_fossil"]}
    sel = df[df["pathway"].isin(rows.get(powertrain, []))]
    if sel.empty:
        return None
    return {"mean_dqi": float(sel[["rel", "comp", "temp", "geo", "tech"]].to_numpy(float).mean()),
            "proxy_share": 1.0, "synthetic": False, "gapfill_max": 4}       # ICCT (2021) EU/US-based factors


def _merge(badges: list[tuple[dict | None, float]]) -> dict | None:
    b = [(d, abs(x)) for d, x in badges if d and x]
    tot = sum(x for _, x in b)
    if not tot:
        return None
    return {"mean_dqi": sum(d["mean_dqi"] * x for d, x in b) / tot,
            "proxy_share": sum(d["proxy_share"] * x for d, x in b) / tot,
            "synthetic": any(d["synthetic"] for d, _ in b), "gapfill_max": max(d["gapfill_max"] for d, _ in b)}


def _dist(samples, unit: str, dq: dict | None = None) -> dict:
    x = np.atleast_1d(np.asarray(samples, dtype=float))
    d = summarise(x, unit)
    if x.size == 1:                       # deterministic: exact, no percentile round-off
        d.update(median=float(x[0]), mean=float(x[0]), p5=float(x[0]), p95=float(x[0]))
    if dq:
        d["dq"] = dq
    return d


@shared_cache(maxsize=8)    # bounded: each entry is a whole LCI system, keyed by a value from the request body
def _system(recycled_content: float | None):
    """The LCI system for a scenario: metal recycled shares only when the scenario sets them (engine/recycled.py)."""
    base = _model()[0]
    return base if recycled_content is None else recycled.with_metals(base, recycled_content)


def _contrib(demand: dict[str, float], system=None) -> dict[str, float]:
    system = system or _model()[0]
    if not demand:
        return {}
    r = system.solve(demand)
    row = r.contributions[system.categories.index("gwp100")]
    return {p.id: float(row[j]) for j, p in enumerate(system.processes) if row[j]}


def eol_year(scenario: dict) -> int:
    """N7: the vehicle reaches end of life after its lifetime (purchase year + lifetime years)."""
    return int(scenario["purchase_year"]) + int(scenario["lifetime_years"])


def _run(vehicle_id: str, scenario: dict, n: int = 1, seed: int = unc.SEED, template: dict | None = None) -> dict:
    """Life cycle as arrays of n runs (n = 1: deterministic). `scenario` must be resolved. A vehicle 'profile'
    (the e-3W case, validation/cs_e3w.py) sets battery replacements, OEM-average assembly and end of life scaled by
    kerb mass, no A/C and the vehicles per logistics trip (A-E3W-04..06, A-E3W-09). `template`: run a modified copy
    of the vehicle (sensitivities)."""
    system = _system(scenario.get("recycled_content"))
    v = template or _vehicle(vehicle_id)
    veh, bom = v["vehicle"], v["bom"]
    prof = veh.get("profile") or {}
    k = float(prof.get("mass_scale", 1.0))
    if prof.get("assembly") == "oem-average":
        asm = max(p for p in system.p_index if p.startswith("vehicle-assembly-in-avg-"))
    else:
        asm, _ = csp.assembly_process(veh["id"], system.p_index)
    cls = PT_CLASS[veh["powertrain"]]
    u = scn.use_inputs(veh, scenario)
    repl = greet_car.replacements(GREET_PT[cls])
    shift = battery.vehicle_origin_shift(system, battery_demand(system, veh, bom, asm), scenario["cell_origin"],
                                         scenario["grid_scenario"], int(scenario["purchase_year"]))
    shift += recycled.battery_delta(system, bom, recycled.battery_share(scenario), scenario["eol_mode"])
    eol_t = eol.terms(system, veh, bom, scenario["eol_mode"], eol_year(scenario))
    if prof:
        if not prof.get("air_conditioning", True):
            eol_t.pop("refrigerant", None)
        c, dm = eol_t["processing"]
        eol_t["processing"] = (c * k, {p: a * k for p, a in dm.items()})
    Q = unc.deterministic_intensities(system)[None, :] if n == 1 else unc.intensities(system, "gwp100", n, seed)
    eol_v = eol.evaluate(system, eol_t, Q)
    origin = scenario["cell_origin"] if veh["powertrain"] == "BEV" else "imported_cells"            # A-B-10
    dist = logistics.distribution(csp.OEM.get(veh["id"]), bom, origin, n, seed,
                                  float(prof.get("vehicles_per_trip", logistics.CARS_PER_TRIP)))  # A-L-01..07
    refr = eol.refrigerant_use(int(scenario["lifetime_years"])) if prof.get("air_conditioning", True) else 0.0
    lc = unc.life_cycle_mc(system, veh, bom, u, repl, rho_mode=u.rho, rho_fixed=scenario["real_world_factor"] is not None,
                           fuel_ci=scn.fuel_ci_fn(veh, scenario), cls=cls, n=n, seed=seed, assembly_process=asm,
                           battery_shift=shift, eol=eol_v["net"], refrigerant=refr, distribution=dist["total"],
                           n_battery_replacements=float(prof.get("battery_replacements", 0.0)))
    lc["eol_terms"] = eol_v
    lc["distribution_level"] = dist["level"]
    parts = demand_by_component(veh, bom, producers(system), asm)
    if k != 1.0 and "assembly" in parts:                                                         # A-E3W-04
        extra = (k - 1.0) * lc["by_component"]["assembly"]
        lc["by_component"]["assembly"] = lc["by_component"]["assembly"] + extra
        lc["stages"]["production"] = lc["stages"]["production"] + extra
        lc["total"] = lc["total"] + extra
        lc["cumulative"] = lc["cumulative"] + extra[:, None]
        parts["assembly"] = {p: a * k for p, a in parts["assembly"].items()}
    if scenario.get("io_closure"):                       # N5: truncated supply chain, EXIOBASE India (A-N5-01..06)
        from engine import io_closure
        t = io_closure.closure(veh["id"], veh["powertrain"], n, seed)["total"]
        lc["stages"]["production"] = lc["stages"]["production"] + t
        lc["total"] = lc["total"] + t
        lc["cumulative"] = lc["cumulative"] + t[:, None]
        lc["io_closure"] = t
    total_demand: dict[str, float] = {}
    for d in parts.values():
        for p, a in d.items():
            total_demand[p] = total_demand.get(p, 0.0) + a
    use_dq = (scn.grid_dq(scenario["state"], scenario["grid_scenario"], int(scenario["purchase_year"]),
                          annual_use(veh, u)) if veh["powertrain"] == "BEV" else _fuel_dq(veh["powertrain"]))
    return {"veh": veh, "lc": lc, "parts": parts, "demand": total_demand, "use_dq": use_dq, "system": system,
            "u": u, "repl": repl, "bom": bom, "dist_parts": dist["parts"],
            "battery_replacements": float(prof.get("battery_replacements", 0.0))}


def other_indicators(r1: dict, scenario: dict, div: float, unit_suffix: str) -> list[dict] | None:
    """EF 3.1 particulate matter, acidification, water use and minerals and metals by stage, from a deterministic run
    (engine/indicators.py, A-IND-01..08). None if the factors are not built."""
    from engine import indicators as ind
    from engine.lifecycle import maintenance_demand
    from engine.vehicle import producers
    if not ind.available():
        return None
    system, veh, lc, parts = r1["system"], r1["veh"], r1["lc"], r1["parts"]
    f = ind.factors()
    st = {k: float(np.asarray(v).ravel()[0]) for k, v in lc["stages"].items()}
    groups: dict[str, dict[str, float]] = {"materials": {}, "components_battery": {}, "assembly": {}}
    for comp, d in parts.items():
        g = "components_battery" if comp in BATTERY else "assembly" if comp == "assembly" else "materials"
        for p, a in d.items():
            groups[g][p] = groups[g].get(p, 0.0) + a
    inv: dict[str, dict] = {}
    els: dict[str, dict] = {}
    for g, d in groups.items():
        inv[g], _ = ind.supply_chain(system, d)
        els[g] = ind.elements(system, d)
    inv["distribution"] = ind._empty()
    for part, arr in r1["dist_parts"].items():
        ind._add(inv["distribution"], float(np.asarray(arr).ravel()[0]), f["logistics_class"][part])
    inv["use_energy"] = ind.use_phase(veh, r1["u"], st["use"], scenario)
    # replaced parts through the matrix (not the refrigerant, which has no air-pollutant or water inventory)
    maint = maintenance_demand(r1["bom"], r1["repl"], r1["u"].lifetime_km, producers(system))
    for p, a in groups["components_battery"].items():                          # e-3W battery replacements
        maint[p] = maint.get(p, 0.0) + a * r1["battery_replacements"]
    inv["maintenance"], _ = ind.supply_chain(system, maint)
    els["maintenance"] = ind.elements(system, maint)
    inv["end_of_life"] = ind._empty()
    ind._add(inv["end_of_life"], st["end_of_life"], "electricity")
    scores = {stage: ind.characterise(inv[stage], els.get(stage)) for stage in ind.STAGES}
    totals_inv = {k: sum(inv[sg][k] for sg in ind.STAGES) for k in ind.POLLUTANTS}
    water_m3 = sum(sum(inv[sg]["water"].values()) for sg in ind.STAGES)
    out = []
    for key, name in ind.INDICATORS.items():
        c = f["characterisation"][key]
        out.append({"indicator": key, "name": name, "unit": c["unit"] + unit_suffix,
                    "method": f"EF 3.1 {c['method']}",
                    "total": sum(scores[sg][key] for sg in ind.STAGES) / div,
                    "stages": [{"stage": sg, "value": scores[sg][key] / div} for sg in ind.STAGES]})
    return [*out, {"indicator": "inventory", "name": "Air pollutants and water consumed",
                   "unit": "kg, m3" + unit_suffix, "method": "inventory (A-IND-01..08)",
                   "total": None, "stages": [],
                   "inventory": {**{f"{k}_kg": v / div for k, v in totals_inv.items()}, "water_m3": water_m3 / div}}]


def _n(uncertainty: bool, n_runs: int) -> int:
    if isinstance(n_runs, bool) or not isinstance(n_runs, int | float) or n_runs != int(n_runs) \
            or not 1 <= int(n_runs) <= 10_000:
        raise ValueError("The number of runs must be a whole number from 1 to 10,000.")
    return int(n_runs) if uncertainty else 1


def _ghg_split(r: dict, s: dict, div: float, unit: str) -> dict:
    """PDF §4.1: fossil, biogenic and land-use GHGs reported separately (A-U-20); they sum to the total in every run."""
    system, lc = r.get("system") or _model()[0], r["lc"]
    inv = system.solve(r["demand"]).inventory if r["demand"] else None
    cf = system.cfs["gwp100"]

    def lci(flow: str) -> float:
        return float(inv[system.e_index[flow]] * cf.get(flow, 0.0)) if inv is not None and flow in system.e_index else 0.0
    sh = scn.use_gas_shares(r["veh"], s)
    use = lc["stages"]["use"]
    luc = use * sh["land_use"] + lci("co2-luc-air")
    bio = use * sh["biogenic"] + lci("ch4-biogenic-air")
    return {"fossil": _dist((lc["total"] - luc - bio) / div, unit), "biogenic": _dist(bio / div, unit),
            "luc": _dist(luc / div, unit)}


def assess(vehicle_id: str, scenario: dict, run: dict | None = None, uncertainty: bool = True,
           n_runs: int = unc.N_RUNS, seed: int = unc.SEED, bom_overrides: list[dict] | None = None) -> dict:
    """One vehicle under one scenario. `bom_overrides`: a build-your-own vehicle (A-V-14..17), run through the
    same life cycle on a modified copy of the catalogue car; the answer then has `built_vehicle`."""
    s = scn.resolve(with_defaults(vehicle_id, scenario))
    template, built = built_vehicle(vehicle_id, bom_overrides) if bom_overrides else (None, None)
    r = run or _run(vehicle_id, s, _n(uncertainty, n_runs), seed, template=template)
    veh, lc, parts = r["veh"], r["lc"], r["parts"]
    fu = s["functional_unit"]
    if fu == "vehicle_km":
        div, unit = float(s["lifetime_km"]), "kg CO2e/km"
    elif fu == "vehicle":
        div, unit = 1.0, "kg CO2e"
    else:
        if not veh.get("battery_kwh"):
            raise ValueError("This vehicle has no traction battery, so it cannot be counted per kWh. Choose per km or per "
                             "vehicle.")
        div, unit = float(veh["battery_kwh"]), "kg CO2e/kWh"
    bc = lc["by_component"]
    mat_d: dict[str, float] = {}
    bat_d: dict[str, float] = {}
    for comp, d in parts.items():
        tgt = bat_d if comp in BATTERY else None if comp == "assembly" else mat_d
        if tgt is not None:
            for p, a in d.items():
                tgt[p] = tgt.get(p, 0.0) + a
    st = lc["stages"]
    zero = np.zeros_like(lc["total"])
    values = {
        "materials": (sum((x for c, x in bc.items() if c not in BATTERY | {"assembly"}), zero), _dq(_contrib(mat_d, r.get("system")))),
        "components_battery": (sum((x for c, x in bc.items() if c in BATTERY), zero), _dq(_contrib(bat_d, r.get("system")))),
        "assembly": (bc.get("assembly", zero), _dq(_contrib(parts["assembly"], r.get("system")))),
        **({"supply_chain_io": (lc["io_closure"], None)} if "io_closure" in lc else {}),
        "distribution": (st["distribution"], None),
        "use_energy": (st["use"], r["use_dq"]),
        "maintenance": (st["maintenance"] + st["battery_replacement"], None),
        "end_of_life": (st["end_of_life"], None),
    }
    if _synthetic(veh):            # made-up masses and lab energy: every stage they drive, and the total, say so
        for k in ("materials", "components_battery", "assembly", "use_energy"):
            x, dq = values[k]
            values[k] = (x, _mark_synthetic(dq))
    stages = [{"stage": k, "value": _dist(x / div, unit, dq)} for k, (x, dq) in values.items()
              if veh["powertrain"] in ("BEV", "strong-hybrid") or k != "components_battery" or x.any()]
    total_dq = _merge([(dq, float(np.median(x))) for x, dq in values.values()])
    if _synthetic(veh):
        total_dq = _mark_synthetic(total_dq)
    # Sankey: deterministic contributions (hotspot ranking)
    contrib = _contrib(r["demand"], r.get("system"))
    prod_det = sum(contrib.values())
    hot = sorted(contrib.items(), key=lambda kv: -abs(kv[1]))[:8]
    nodes = [{"id": p, "label": p} for p, _ in hot] + [{"id": k, "label": k} for k in ("production", *list(values)[3:], "total")]
    links = [{"source": p, "target": "production", "value": x / div} for p, x in hot]
    rest = prod_det - sum(x for _, x in hot)
    if abs(rest) > 1e-9:
        nodes.append({"id": "production-other", "label": "other production processes"})
        links.append({"source": "production-other", "target": "production", "value": rest / div})
    links.append({"source": "production", "target": "total", "value": prod_det / div})
    det = {k: float(np.median(x)) if x.size == 1 else None for k, (x, _) in values.items()}
    r1 = r if lc["total"].size == 1 else _run(vehicle_id, s, 1, template=template)
    if lc["total"].size > 1:                                   # Sankey values are the deterministic run
        d1 = r1["lc"]["stages"]
        det.update(distribution=float(d1["distribution"][0]), use_energy=float(d1["use"][0]), maintenance=float(d1["maintenance"][0] + d1["battery_replacement"][0]),
                   end_of_life=float(d1["end_of_life"][0]))
        if "io_closure" in d1:
            det["supply_chain_io"] = float(d1["io_closure"][0])
    links += [{"source": k, "target": "total", "value": det[k] / div} for k in list(values)[3:]
              if det[k] and det[k] > 0]                     # a CFF end-of-life credit is not a flow into the total
    return {"vehicle_id": vehicle_id, "scenario": s, "indicator": "gwp100",
            "total": _dist(lc["total"] / div, unit, total_dq), "stages": stages,
            "ghg_split": _ghg_split(r, s, div, unit),
            "other_indicators": other_indicators(r1, s, div, {"vehicle_km": "/km", "vehicle": "",
                                                               "battery_kwh": "/kWh"}[fu]),
            "sankey": {"nodes": nodes, "links": links},
            **({"built_vehicle": built} if built else {})}


def compare(alternatives: list[dict], grid_scenarios: list[str] | None = None, n_runs: int = unc.N_RUNS,
            seed: int = unc.SEED, uncertainty: bool = True) -> dict:
    """compare_now, shared with the same request made at the same time or within RECENT_S seconds (A-DEP-11): the
    Compare page asks /compare and /insights with one body, and both need this result."""
    try:
        key = json.dumps([alternatives, grid_scenarios, n_runs, seed, uncertainty], sort_keys=True, allow_nan=False)
    except (TypeError, ValueError):            # not plain JSON: nothing to share, the checks below will say why
        return compare_now(alternatives, grid_scenarios, n_runs, seed, uncertainty)
    # the model and grid table in use are part of the key: reloading the calculator data starts afresh
    return copy.deepcopy(_compare_recent(key, unc._Same(_model()), unc._Same(scn.grid_table())))


RECENT_S = 120.0


def _parse_recent(v: str | None) -> float | None:
    """BHARATLCA_RESULT_REUSE_S as seconds; None when unset; a value that is not a number counts as unset, with a
    warning, so an operator's typo never makes a visitor's comparison fail."""
    v = (v or "").strip()
    if not v:
        return None
    try:
        return max(float(v), 0.0)
    except ValueError:
        log.warning("BHARATLCA_RESULT_REUSE_S=%r is not a number of seconds; using %g", v, RECENT_S)
        return None


_RECENT_ENV = (None, None)                              # (text read, seconds): parsed once per value, not per call


def _recent_s() -> float:
    global _RECENT_ENV
    v = os.environ.get("BHARATLCA_RESULT_REUSE_S")
    if _RECENT_ENV[0] != v:
        _RECENT_ENV = (v, _parse_recent(v))
    if _RECENT_ENV[1] is not None:
        return _RECENT_ENV[1]
    return 0.0 if "pytest" in sys.modules else RECENT_S


@shared_cache(maxsize=16, ttl=_recent_s)
def _compare_recent(key: str, _model_ref, _grid_ref) -> dict:
    alternatives, grid_scenarios, n_runs, seed, uncertainty = json.loads(key)
    return compare_now(alternatives, grid_scenarios, n_runs, seed, uncertainty)


def compare_now(alternatives: list[dict], grid_scenarios: list[str] | None = None, n_runs: int = unc.N_RUNS,
                seed: int = unc.SEED, uncertainty: bool = True) -> dict:
    """Per grid scenario: each alternative's result, every pair's P(A < B) and break-even km over paired runs
    (common random numbers: one seed for all alternatives), and cumulative curves with a 90 % band."""
    if not 2 <= len(alternatives) <= 4:
        raise ValueError("Compare two to four alternatives.")
    labels = [a["label"] for a in alternatives]
    if len(set(labels)) != len(labels):
        raise ValueError("Give each alternative its own label.")
    n = _n(uncertainty, n_runs)
    results, pairwise, curves = [], [], []
    for gs in _grid_scenarios(grid_scenarios):
        runs = {}
        for a in alternatives:
            sc = scn.resolve(with_defaults(a["vehicle_id"], a["scenario"]) | {"grid_scenario": gs})
            run = _run(a["vehicle_id"], sc, n, seed)
            runs[a["label"]] = run
            results.append({"label": a["label"], "grid_scenario": gs, "result": assess(a["vehicle_id"], sc, run)})
            cum = run["lc"]["cumulative"]
            curves.append({"label": a["label"], "grid_scenario": gs, "km": run["lc"]["km"].tolist(),
                           "median": np.median(cum, axis=0).tolist(), "p5": np.percentile(cum, 5, axis=0).tolist(),
                           "p95": np.percentile(cum, 95, axis=0).tolist()})
        for i, la in enumerate(labels):
            for lb in labels[i + 1:]:
                a, b = runs[la]["lc"], runs[lb]["lc"]
                pr = {"a": la, "b": lb, "grid_scenario": gs, "p_a_lower": float(np.mean(a["total"] < b["total"]))}
                if len(a["km"]) == len(b["km"]) and np.allclose(a["km"], b["km"]):
                    be = unc.breakeven_runs(a["km"], a["cumulative"], b["cumulative"])
                    ok = ~np.isnan(be)
                    pr["p_breakeven_within_lifetime"] = float(ok.mean())
                    if ok.any():                                # A-U-18: over runs that cross within the lifetime
                        pr["breakeven_km"] = _dist(be[ok], "km")
                pairwise.append(pr)
    return {"results": results, "pairwise": pairwise, "cumulative_curves": curves}


def release_memory() -> None:
    """Hand freed memory back to the system after a large calculation (glibc malloc_trim; nothing elsewhere).
    Python's allocator keeps freed blocks in its arenas, so without this the process stays at its peak."""
    global _trim
    if _trim is None:
        try:
            import ctypes
            _trim = ctypes.CDLL("libc.so.6").malloc_trim
        except (OSError, AttributeError):        # macOS, musl: no malloc_trim
            _trim = False
    if _trim:
        _trim(0)


_trim = None
GRID_SCENARIOS = ("slow", "planned", "accelerated")


def _grid_scenarios(given) -> list[str]:
    """At most the three grid scenarios, each once (a longer list would only multiply the Monte Carlo work)."""
    if not given:
        return list(GRID_SCENARIOS)
    if not isinstance(given, list) or not all(isinstance(g, str) for g in given):
        raise ValueError("Grid scenarios must be a list such as [\"planned\"].")
    out = list(dict.fromkeys(given))
    if any(g not in GRID_SCENARIOS for g in out):
        raise ValueError("Unknown grid scenario. Choose slow, planned or accelerated.")
    return out


def insights(alternatives: list[dict], grid_scenarios: list[str] | None = None, n_runs: int = unc.N_RUNS,
             seed: int = unc.SEED) -> list[dict]:
    """Rule-template sentences for a compare request (insights/rules.py, no LLM)."""
    from insights.rules import generate
    pts = {a["label"]: _vehicle(a["vehicle_id"])["vehicle"]["powertrain"] for a in alternatives}
    return generate(compare(alternatives, grid_scenarios, n_runs, seed), alternatives, pts)


def map_values(metric: str, year: int, alt_vehicle_id: str | None = None, bev_vehicle_id: str | None = None,
               scenario: dict | None = None, n_runs: int = unc.N_RUNS, seed: int = unc.SEED) -> dict:
    """One value per state for the State map (contract MapRequest / MapResult). States without grid factors (e.g.
    Andaman & Nicobar, Ladakh: not in the CEA database) are omitted, never filled."""
    sc = dict(scenario or {})
    states = sorted(scn.grid_table()["state_code"].unique())
    if metric == "grid_ef":
        gs, basis = sc.get("grid_scenario", "planned"), sc.get("grid_basis", "consumption")
        rows = grid_factors(None, year, year, gs, basis)
        if not rows:
            raise ValueError(f"There are no grid factors for {int(year)}. Choose another year.")
        return {"metric": metric, "unit": "kg CO2/kWh (station CO2, state periphery)",
                "values": [{"state": r["state"], "value": r["ef"], "p5": r["ef"], "p95": r["ef"]} for r in rows]}
    if metric not in ("bev_minus_alt", "p_bev_lower"):
        raise ValueError("Choose what the map shows from the list.")
    if not alt_vehicle_id:
        raise ValueError("Choose the vehicle to compare with.")
    bev_id = bev_vehicle_id or next(v["id"] for v in vehicles() if v["powertrain"] == "BEV")
    if _vehicle(bev_id)["vehicle"]["powertrain"] != "BEV":
        raise ValueError("The electric vehicle to compare must be a battery-electric one.")
    n = _n(True, n_runs)
    out = []
    for st in states:
        s = scn.resolve(sc | {"state": st, "purchase_year": year})
        a, b = _run(bev_id, s, n, seed)["lc"], _run(alt_vehicle_id, s, n, seed)["lc"]
        if metric == "p_bev_lower":
            p = float(np.mean(a["total"] < b["total"]))
            out.append({"state": st, "value": p, "p5": p, "p95": p})
        else:
            d = (a["total"] - b["total"]) / float(s["lifetime_km"]) * 1000.0           # paired runs, g CO2e/km
            out.append({"state": st, "value": float(np.median(d)), "p5": float(np.percentile(d, 5)),
                        "p95": float(np.percentile(d, 95))})
    unit = "probability" if metric == "p_bev_lower" else "g CO2e/km (BEV minus alternative)"
    return {"metric": metric, "unit": unit, "values": out}


_BATTERY_WORDS = {"chemistries": "battery chemistries", "cell_origins": "where the cells come from",
                  "eol_options": "end-of-life options"}


def battery_cases(chemistries=None, cell_origins=None, eol_options=None, eol_mode: str = "cff",
                  grid_scenario: str = "planned", d: float | None = None, n_runs: int = 1000,
                  seed: int = unc.SEED) -> dict:
    """CS-B per kWh (engine/battery.py): every case on the same draws; P(LFP < NMC-811) per origin and EoL."""
    chems = list(chemistries or battery.CHEMS)
    origins = list(cell_origins or battery.ORIGINS)
    eols = list(eol_options or battery.EOL)
    for xs, allowed, name in ((chems, battery.CHEMS, "chemistries"), (origins, battery.ORIGINS, "cell_origins"),
                              (eols, battery.EOL, "eol_options")):
        bad = [x for x in xs if x not in allowed]
        if bad or not xs:
            raise ValueError(f"Choose {_BATTERY_WORDS[name]} from the list.")
    if grid_scenario not in ("slow", "planned", "accelerated"):
        raise ValueError("Unknown grid scenario. Choose slow, planned or accelerated.")
    d = battery.SOH_RETIRE * battery.LIFE_RATIO if d is None else float(d)
    if not 0 <= d <= 1:
        raise ValueError("The second-life share must be between 0 and 1.")
    n = _n(True, n_runs)
    system = _model()[0]
    unit = "kg CO2e/kWh"
    runs, cases = {}, []
    for c in chems:
        for o in origins:
            for e in eols:
                x = battery.pack_per_kwh(system, c, o, e, method=eol_mode, n=n, seed=seed, grid_scenario=grid_scenario,
                                         d=d)
                runs[(c, o, e)] = x["total"]
                cases.append({"chemistry": c, "cell_origin": o, "eol": e, "total": _dist(x["total"], unit),
                              "production": _dist(x["production"], unit),
                              "by_group": {g: float(np.median(v)) for g, v in x["by_group"].items()},
                              "origin_change": {g: float(v) for g, v in x["delta"].items()},
                              "eol_terms": {k: float(np.median(v)) for k, v in x["eol"].items()}})
    p = [{"cell_origin": o, "eol": e, "p": float(np.mean(runs[("LFP", o, e)] < runs[("NMC811", o, e)]))}
         for o in origins for e in eols if "LFP" in chems and "NMC811" in chems]
    return {"unit": unit, "eol_mode": eol_mode, "cases": cases, "p_lfp_lower": p,
            "pack_kg_per_kwh": {c: float(sum(battery.pack_kg_per_kwh(c).values())) for c in chems}}


# ---------------------------------------------------------------- N4 data-gap ranking, precomputed (A-G-08)
GAP_CASES = ("CS-A", "CS-B")
SHIPPED_GAPS = Path(__file__).resolve().parents[1] / "data" / "processed"
_gaps_lock = threading.Lock()
_gaps_proc: subprocess.Popen | None = None


def gaps_dir() -> Path:
    """Where a rebuild writes the ranking: $BHARATLCA_GAPS_DIR (the hosted copy: /tmp/gaps), else data/processed."""
    return Path(os.environ.get("BHARATLCA_GAPS_DIR") or SHIPPED_GAPS)


def gaps_file(case_study: str) -> Path | None:
    """The newest ranking file for a case: a rebuilt one first, then the one shipped with the code."""
    name = f"gaps_{case_study}.json"
    for d in dict.fromkeys((gaps_dir(), SHIPPED_GAPS)):
        if (d / name).is_file():
            return d / name
    return None


@lru_cache(maxsize=8)
def _gaps_read(path: str, mtime: float) -> dict:
    return json.loads(Path(path).read_text())


def gaps_record(case_study: str) -> dict:
    """The stored ranking of one case study: {case_study, built_at, ranking, ...} (scripts/build_gaps.py)."""
    f = gaps_file(case_study)
    if f is None:
        raise NotReady("The data-gap ranking is not built yet. An admin can build it with Maintenance, "
                       "Reload the calculator data.")
    try:
        rec = _gaps_read(str(f), f.stat().st_mtime)
        if not isinstance(rec["ranking"], list):           # a record without a ranking is damaged
            raise TypeError("ranking is not a list")
        return rec
    except (OSError, ValueError, KeyError, TypeError) as e:
        # a damaged file is the site's fault, not the visitor's: 503, never "some values are not valid"
        log.warning("data-gap ranking %s cannot be read: %s", f, e)
        raise NotReady("The data-gap ranking cannot be read right now. An admin can rebuild it with Maintenance, "
                       "Reload the calculator data.") from e


def gaps(case_study: str = "CS-A", top: int = 10) -> list[dict]:
    """N4 data-gap ranking, Eq. (2) (engine/sensitivity.py), read from the file scripts/build_gaps.py writes. The
    Morris and Sobol runs behind it take minutes and more than a gigabyte of memory, so they never run inside a
    request (A-G-08)."""
    if case_study not in GAP_CASES:
        raise ValueError("Choose a case study from the list: CS-A or CS-B.")
    if top < 1:
        raise ValueError("Show at least one row.")
    return gaps_record(case_study)["ranking"][:top]


def rebuild_gaps() -> str:
    """Start scripts/build_gaps.py in its own process (memory goes back when it ends). Returns "started" or
    "running". Off under pytest unless BHARATLCA_GAPS_REBUILD=on (a rebuild takes minutes)."""
    global _gaps_proc
    flag = os.environ.get("BHARATLCA_GAPS_REBUILD", "").strip().lower()
    if flag in ("0", "off", "false", "no") or (not flag and "pytest" in sys.modules):
        return "off"
    with _gaps_lock:
        if _gaps_proc is not None and _gaps_proc.poll() is None:
            return "running"
        out = gaps_dir()
        out.mkdir(parents=True, exist_ok=True)
        root = Path(__file__).resolve().parents[1]
        _gaps_proc = subprocess.Popen([sys.executable, "-m", "scripts.build_gaps", "--out", str(out)], cwd=root,
                                      stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, start_new_session=True)
        return "started"


def gaps_rebuilding() -> bool:
    return _gaps_proc is not None and _gaps_proc.poll() is None


def grid_factors(state: str | None = None, year_from: int | None = None, year_to: int | None = None,
                 scenario: str = "planned", basis: str = "consumption") -> list[dict]:
    if scenario not in ("slow", "planned", "accelerated", "historical"):
        raise ValueError("Unknown grid scenario. Choose slow, planned, accelerated or historical.")
    if basis not in ("consumption", "production"):
        raise ValueError("Choose consumption or production as the basis.")
    g = scn.grid_table()
    g = g[g["scenario"] == scenario]
    if state:
        g = g[g["state_code"] == state]
        if g.empty:
            raise NotFound("There are no grid factors for that state. Choose one from the list.")
    if year_from is not None:
        g = g[g["year"] >= year_from]
    if year_to is not None:
        g = g[g["year"] <= year_to]
    return [{"state": r.state_code, "year": int(r.year), "scenario": r.scenario, "basis": basis,
             "ef": float(getattr(r, f"ef_{basis}")), "td_loss": float(r.td_loss), "synthetic": bool(r.is_synthetic)}
            for r in g.sort_values(["state_code", "year"]).itertuples()]
