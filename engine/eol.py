"""N7 vehicle end of life, basic version (Round 1 PDF §2 N7, §4.1 "End-of-life: cut-off by default, Circular
Footprint Formula as an option"). Inputs and assumptions A-N7-01..06: ingestion/etl/eol_n7.py.

Every term is linear in the process intensities q, so it is carried as (constant, demand) and scored on the same
Monte Carlo draws as the rest of the life cycle (and as an extra demand in the Sobol model):

    processing       f x E_disposal x EF_IN,base  (constant: the grid is a scenario)  (cut-off and CFF)
    metals (CFF)     (1-A) R2 [ m_steel (q_scrap-EAF - q_BF-BOF) + m_al (q_secondary - q_primary) ]
    battery (CFF)    c x kWh x CS-B recycling term per kWh (burden - virgin credit - graphite credit),
                     c = BWMR 2022 EV battery collection minimum (70 %), A-N7-05
    refrigerant      m (1 - x) (1 - f eta_formal) GWP_HFC-134a, vented A/C charge  (both modes; A-N7-13)
    with f = formal share (EPR minimum in the end-of-life year), R2 = f Y_formal + (1 - f) Y_informal.
"""
from __future__ import annotations

import numpy as np

from engine import uncertainty as unc
from engine.lca import System

STEEL_FLOWS = ("steel", "cast-iron")                 # A-N7-06 (stainless: no Indian secondary route)
ALU_FLOWS = ("aluminium-wrought", "aluminium-cast")
P_STEEL_V, P_STEEL_R = "steel-crude-bf-bof-in-2023", "steel-crude-scrap-eaf-in-2023"
P_AL_V, P_AL_R = "aluminium-primary-in-2023", "aluminium-secondary-in-2023"
MODES = ("cutoff", "cff")


def formal_share(eol_year: int) -> float:
    from ingestion.etl import eol_n7
    return eol_n7.epr_steel_target(eol_year)                                       # A-N7-01


def refrigerant_use(lifetime_years: float) -> float:
    """kg CO2e of A/C refrigerant leaked and serviced over the use phase (A-N7-10..12); counted in maintenance."""
    from ingestion.etl import ipcc_mac
    return ipcc_mac.use_kg(lifetime_years) * ipcc_mac.gwp()


def refrigerant_eol(f: float) -> float:
    from ingestion.etl import ipcc_mac
    return ipcc_mac.eol_kg(f) * ipcc_mac.gwp()


def terms(system: System, vehicle: dict, bom: list[dict], mode: str, eol_year: int,
          informal_yield: float | None = None) -> dict[str, tuple[float, dict[str, float]]]:
    """{term: (constant kg CO2e, {process: amount})}; the term's value is constant + q . demand."""
    if mode not in MODES:
        raise ValueError(f"eol_mode must be one of {MODES}")
    from ingestion.etl import eol_n7
    f = formal_share(eol_year)
    from engine import battery
    from engine.scenario import GRID_BASE_YEAR
    out = {"processing": (f * eol_n7.disposal_kwh() * battery.india_ef(GRID_BASE_YEAR), {}),   # A-N7-02
           "refrigerant": (refrigerant_eol(f), {})}                                         # A-N7-13
    if mode == "cutoff":
        return out
    from engine.battery import CFF_A
    y_formal = eol_n7.recyclability()
    y_inf = y_formal if informal_yield is None else float(informal_yield)            # A-N7-04 (provisional)
    r2 = f * y_formal + (1 - f) * y_inf
    mass = {}
    for b in bom:
        mass[b["material_flow_id"]] = mass.get(b["material_flow_id"], 0.0) + float(b.get("mass_kg") or 0.0)
    k = (1 - CFF_A) * r2
    m_st, m_al = sum(mass.get(x, 0.0) for x in STEEL_FLOWS), sum(mass.get(x, 0.0) for x in ALU_FLOWS)
    metals = {P_STEEL_R: k * m_st, P_STEEL_V: -k * m_st, P_AL_R: k * m_al, P_AL_V: -k * m_al}
    out["metals"] = (0.0, metals)
    chem = next((b["material_flow_id"].split("-", 1)[1].upper() for b in bom
                 if b["material_flow_id"].startswith("cathode-")), None)
    if vehicle["powertrain"] == "BEV" and chem in battery.CHEMS and vehicle.get("battery_kwh"):   # A-N7-05
        lin = battery.eol_linear(system, chem)
        s = eol_n7.ev_battery_collection(eol_year) * float(vehicle["battery_kwh"])
        out["battery"] = (s * (lin["burden"] - lin["virgin"]), {p: -s * a for p, a in lin["f_graphite"].items()})
    return out


def evaluate(system: System, t: dict[str, tuple[float, dict[str, float]]], Q: np.ndarray) -> dict[str, np.ndarray]:
    """Arrays of len(Q) per term, plus 'net'."""
    out = {k: c + Q @ unc.demand_vector(system, d) for k, (c, d) in t.items()}
    out["net"] = sum(out.values())
    return out


def linear(system: System, t: dict[str, tuple[float, dict[str, float]]]) -> tuple[float, np.ndarray]:
    """(constant, demand vector) of the whole end of life, for the Sobol model."""
    c = sum(x for x, _ in t.values())
    v = np.zeros(len(system.processes))
    for _, d in t.values():
        v = v + system.demand_vector(d)
    return c, v
