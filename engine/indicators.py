"""EF 3.1 indicators beyond GWP100: particulate matter, acidification, water use, minerals and metals (Round 1 PDF
§4.1; Table 4 'Representative'). Factors: data/processed/indicator_factors.json (ingestion/etl/indicators.py,
assumptions A-IND-01..08). Deterministic, at the modes of the same run that gives the GWP100 result.

  production    every process j of the solved supply chain: fossil CO2_j x pollutant ratio of its class
  distribution  logistics parts (road, sea) x EXIOBASE transport ratios
  use           BEV: generation CO2 x NTPC ratios; ICE: well-to-tank CO2e x fuel-supply ratios + tailpipe (BS VI
                NOx, GREET exhaust PM2.5 and SOx); every car: brake and tyre wear PM2.5 (GREET)
  maintenance   replaced parts (and e-3W battery replacements) through the process matrix, as production
  end of life   end-of-life CO2e x NTPC ratios
  characterised EF 3.1: PM (disease incidence), acidification (mol H+ eq), water (m3 world eq, AWARE by country),
                minerals and metals (kg Sb eq, element content of the BOM and of the replaced parts)
"""
from __future__ import annotations

import json
import re
from functools import cache
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FACTORS = ROOT / "data" / "processed" / "indicator_factors.json"
POLLUTANTS = ("nox", "sox", "pm25", "nh3")
INDICATORS = {"pm": "Particulate matter", "acidification": "Acidification", "water": "Water use",
              "resources": "Resource use, minerals and metals"}
STAGES = ("materials", "components_battery", "assembly", "distribution", "use_energy", "maintenance", "end_of_life")


@cache
def factors() -> dict:
    return json.loads(FACTORS.read_text())


def available() -> bool:
    return FACTORS.exists()


def process_class(pid: str) -> str:
    for pat, cls in factors()["process_class"]:
        if re.search(pat, pid):
            return cls
    raise KeyError(f"no indicator class for process {pid} (ingestion/etl/indicators.py PROCESS_CLASS)")


def _empty() -> dict:
    return {**{k: 0.0 for k in POLLUTANTS}, "water": {}}


def _add(inv: dict, co2: float, cls: str) -> None:
    r = factors()["ratios"][cls]
    for k in POLLUTANTS:
        inv[k] += co2 * r[k]
    inv["water"][r["region"]] = inv["water"].get(r["region"], 0.0) + co2 * r["water"]


def _scale(inv: dict, k: float) -> dict:
    return {**{p: inv[p] * k for p in POLLUTANTS}, "water": {g: w * k for g, w in inv["water"].items()}}


def supply_chain(system, demand: dict[str, float]) -> tuple[dict, float]:
    """(inventory, fossil CO2 kg) of a demand solved through the process matrix."""
    inv = _empty()
    if not demand:
        return inv, 0.0
    r = system.solve(demand)
    _, B, _ = system.matrices()
    co2 = np.asarray(B[system.e_index["co2-fossil-air"], :].todense()).ravel() * r.supply \
        if "co2-fossil-air" in system.e_index else np.zeros(len(system.processes))
    for j, p in enumerate(system.processes):
        if co2[j]:
            _add(inv, float(co2[j]), process_class(p.id))
    return inv, float(co2.sum())


def elements(system, demand: dict[str, float]) -> dict[str, float]:
    """kg of each element in the final demand (BOM materials), by the producing process's reference flow."""
    comp = factors()["composition"]
    out: dict[str, float] = {}
    for pid, kg in demand.items():
        flow = system.processes[system.p_index[pid]].reference_flow
        for el, share in comp.get(flow, {}).items():
            out[el] = out.get(el, 0.0) + kg * share
    return out


def characterise(inv: dict, els: dict[str, float] | None = None) -> dict[str, float]:
    c = factors()["characterisation"]
    pm = sum(inv[k] * c["pm"]["factors"][k]["cf"] for k in POLLUTANTS)
    ac = sum(inv[k] * c["acidification"]["factors"][k]["cf"] for k in ("nox", "sox", "nh3"))
    wf = c["water"]["factors"]
    water = sum(m3 * wf.get(g, wf["default"])["cf"] for g, m3 in inv["water"].items())
    rf = c["resources"]["factors"]
    res = sum(kg * rf[el]["cf"] for el, kg in (els or {}).items() if el in rf)
    return {"pm": pm, "acidification": ac, "water": water, "resources": res}


def use_phase(vehicle: dict, u, use_co2e: float, scenario: dict) -> dict:
    """Use-phase inventory: energy supply + tailpipe + brake and tyre wear (A-IND-04)."""
    from engine import scenario as scn
    from engine.lifecycle import annual_km
    f = factors()
    inv = _empty()
    km = float(np.sum(annual_km(u.lifetime_km, u.lifetime_years)))
    vo = f["vehicle_operation"]
    if vehicle["powertrain"] == "BEV":
        _add(inv, use_co2e / u.grid_lc, "electricity")          # generation CO2 (CEA combustion basis)
    else:
        mj = km * vehicle["lab_energy"] * u.mj_per_l_or_kg * u.rho
        b = u.fuel.bio_energy_share
        fuel = "cng" if vehicle["powertrain"] == "CNG" else "petrol"
        _add(inv, (1 - b) * mj * max(u.fuel.wtw_fossil - f["ttw"][fuel], 0.0), f["fuel_class"][fuel])
        if b:
            bio = scn.e20_pathway(scenario["e20_feedstock"], False)[0].wtw_bio
            _add(inv, b * mj * bio, f["fuel_class"]["ethanol"])
        inv["nox"] += km * vo["nox_bs6"][fuel] / 1000
        inv["pm25"] += km * vo["pm25_exhaust"][fuel] / 1000
        inv["sox"] += km * vo["sox"][fuel] / 1000
    inv["pm25"] += km * vo["pm25_wear"]["petrol"] / 1000            # every powertrain
    return inv

