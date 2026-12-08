"""Vehicle life cycle (Round 1 PDF §4.3): production + use phase + maintenance + battery replacement (+ end of life, N7).

    GHG_life = production (engine/vehicle.py)
             + distribution  inbound parts, plant to dealer, import shipping (engine/logistics.py, A-L-01..06)
             + use       Eq. (1) for BEV, d FC rho [(1-b) WTW_fossil + b WTW_bio] for ICE / CNG / hybrid
             + maintenance  replaced tyres, 12 V battery and fluids, per km (PDF: "added per km"),
                            + A/C refrigerant leaked and topped up over the lifetime (IPCC 2006, A-N7-10..12)
             + n_rep x traction battery (cells + pack)                   (PDF: "expected battery replacement")
             + end of life  (N7, engine/eol.py: cut-off by default, CFF as an option; A-U-08)

Every input is a plain number or array in `UseInputs`, so Monte Carlo / Sobol can vary them; the defaults are set by
the case-study runner (validation/cs_a_lifecycle.py) from the data layers, not here.

Assumptions register:
  A-U-01  Lifetime 15 years / 150 000 km (PDF §4.3 default), uniform km per year (no mileage degradation;
          Bieker 2021 uses 3 %/yr: sensitivity).
  A-U-02  Real-world factors rho from the ICCT India review (p. 10, Table 8): ICE 1.24 and HEV 1.27 = the means
          across the six studies; BEV 1.34 = Bieker (2021) without charging losses (Table 8's 1.6 = 1.34 / 0.85;
          our e_lab is already at the wall socket, A-V-04, so 1.6 would count charging twice; the other studies
          do not separate charging). Bieker's single-study HEV 1.50 is the top of the range, not the default.
          Ranges for uncertainty: ICE 1.0-1.34, HEV 1.0-1.50, BEV 1.0-1.46 (Abdul-Manan, no charging loss).
  A-U-03  Electricity life cycle: the state factor is station CO2 only (A-N1-01); the use phase multiplies it by
          m = (Indian coal combustion CO2 + boiler CH4/N2O + coal upstream) / combustion CO2 = 1.063
          (ingestion/etl/greet_ethanol.fuel_factors, A-N2-12). Applied to the whole factor: coal is ~95 % of
          Indian power-sector CO2. Infrastructure of power plants is not included.
  A-U-04  Petrol cars run on E20 (20 % v/v, x_E = 0.141 by energy, PPAC ESY 2024-25 feedstock mix, LUC on).
          Type-approval L/km x E20 heating value (29.8 MJ/L): if the test fuel was E0 (32 MJ/L) fuel energy is
          7 % higher, so this choice is conservative for the BEV comparison.
  A-U-05  CNG: kg/km x 50 MJ/kg (methane LHV, as fuels/cng.py); LNG share PPAC FY 2025-26; CBG 0 until SATAT
          data are loaded; slip 0.5 % (A-N2-05). Tailpipe CH4/N2O of petrol is inside ICCT's TTW 'combustion
          CO2e' (Table A.17), so no separate term (tailpipe_non_co2 = 0); CNG tailpipe CH4 is in the slip.
  A-U-06  Maintenance = GREET2 'Car' lifetime replacements (tyre sets 3, 12 V batteries 2, fluid changes) scaled
          from GREET's 278 660 km to our lifetime, times the car's own BOM masses (tyres component, 12 V battery,
          each fluid). Brake pads are not in GREET's inventory: not modelled (~1 kg per set, below cut-off).
  A-U-07  Traction battery replacement: expected count 0 (GREET; ICCT review p. 13: LFP/NMC cycle life
          corresponds to 600 000+ km). Sensitivity: 1 replacement (Gadepalli, Abdul-Manan, Agarwal).
  A-U-08  End of life (N7, engine/eol.py): cut-off by default, i.e. only RVSF dismantling and shredding for the
          formal share (A-N7-01/02) and the A/C charge vented (A-N7-13); recycling credits go to the next product. The Circular Footprint Formula is an
          option (scenario eol_mode 'cff'). Most ICCT-reviewed studies exclude EoL.
  A-U-09  Fuels and all background processes stay at the base year; only the use-phase grid is time-explicit
          (PDF §4.3).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from engine.lca import System
from engine.usephase import FuelPathway, annual_km, bev_use_ghg, cumulative_curve, ice_use_ghg
from engine.vehicle import CELL_FLOW, demand_by_component, producers

LIFETIME_KM = 150_000.0          # A-U-01
LIFETIME_YEARS = 15
RHO = {"ICE": 1.24, "HEV": 1.27, "BEV": 1.34}                       # A-U-02 default
RHO_RANGE = {"ICE": (1.0, 1.34), "HEV": (1.0, 1.50), "BEV": (1.0, 1.46)}   # BEV max: Abdul-Manan, no charging loss
PT_CLASS = {"petrol-E20": "ICE", "diesel": "ICE", "CNG": "ICE", "strong-hybrid": "HEV", "BEV": "BEV"}


@dataclass
class UseInputs:
    """Everything the use phase needs for one vehicle, state, purchase year and grid scenario."""
    lifetime_km: float = LIFETIME_KM
    lifetime_years: int = LIFETIME_YEARS
    rho: float = 1.0
    # BEV (Eq. 1)
    ef_sy: np.ndarray | None = None          # (L,) kg CO2/kWh at the state periphery
    lambda_sy: np.ndarray | None = None      # (L,) T&D loss
    w_h: np.ndarray | None = None            # (24,) charging profile
    pi_h: np.ndarray | None = None           # (24,) national ToD profile (same every year, A-N1-11)
    grid_lc: float = 1.0                     # A-U-03 life-cycle multiplier
    # ICE / CNG / HEV
    mj_per_l_or_kg: float | None = None      # heating value of the lab fuel unit
    fuel: FuelPathway | None = None
    extra: dict = field(default_factory=dict)


def annual_use(vehicle: dict, u: UseInputs) -> np.ndarray:
    """kg CO2e per year of the use phase; the sum equals Eq. (1) / the ICE equation exactly (checked)."""
    d = annual_km(u.lifetime_km, u.lifetime_years)
    if vehicle["powertrain"] == "BEV":
        if vehicle["lab_energy_unit"] != "kWh/km":
            raise ValueError("BEV lab energy must be wall-socket kWh/km (AIS-039)")
        ef = np.asarray(u.ef_sy, dtype=float) * u.grid_lc
        lam = np.asarray(u.lambda_sy, dtype=float)
        pi = np.tile(np.asarray(u.pi_h, dtype=float), (u.lifetime_years, 1))
        w = np.asarray(u.w_h, dtype=float)
        per_year = d * vehicle["lab_energy"] * u.rho * (pi @ w) * ef / (1.0 - lam)
        total = bev_use_ghg(d, vehicle["lab_energy"], u.rho, w, ef, pi, lam)
    else:
        if vehicle["lab_energy_unit"] not in ("L/km", "kg/km"):
            raise ValueError(f"unexpected fuel unit {vehicle['lab_energy_unit']}")
        fc = vehicle["lab_energy"] * u.mj_per_l_or_kg
        per_year = np.array([ice_use_ghg([x], fc, u.rho, u.fuel) for x in d])
        total = ice_use_ghg(d, fc, u.rho, u.fuel)
    if not np.isclose(per_year.sum(), total, rtol=1e-9):
        raise AssertionError("annual use does not add up to the use-phase equation")
    return per_year


def maintenance_demand(bom: list[dict], repl: dict, lifetime_km: float, prod: dict[str, str]) -> dict[str, float]:
    """{process: kg} of replaced parts over the lifetime (A-U-06)."""
    k = lifetime_km / repl["lifetime_km"]
    out: dict[str, float] = {}
    for ln in bom:
        f, c = ln["material_flow_id"], ln["component"]
        n = (repl["tyre_sets"] if c == "tyres" else repl["lead_acid"] if f == "battery-lead-acid"
             else repl["fluids"].get(f, 0.0) if c == "fluids" else 0.0)
        if n:
            out[prod[f]] = out.get(prod[f], 0.0) + ln["mass_kg"] * n * k
    return out


def battery_demand(system: System, vehicle: dict, bom: list[dict], assembly_process: str | None) -> dict[str, float]:
    """Demand of one traction battery (pack materials + cells), for replacements."""
    if vehicle["powertrain"] not in CELL_FLOW:
        return {}
    parts = demand_by_component(vehicle, bom, producers(system), assembly_process)
    out: dict[str, float] = {}
    for comp in ("battery-pack", "cells"):
        for p, a in parts.get(comp, {}).items():
            out[p] = out.get(p, 0.0) + a
    return out


def life_cycle(system: System, vehicle: dict, bom: list[dict], production_kg: float, u: UseInputs, repl: dict,
               n_battery_replacements: float = 0.0, assembly_process: str | None = None, eol: float = 0.0,
               category: str = "gwp100", refrigerant: float = 0.0, distribution: float = 0.0) -> dict:
    """kg CO2e by stage, g CO2e/km and the cumulative curve for one vehicle."""
    prod = producers(system)
    use_y = annual_use(vehicle, u)
    maint = system.solve(maintenance_demand(bom, repl, u.lifetime_km, prod)).score(category) + refrigerant
    bd = battery_demand(system, vehicle, bom, assembly_process)
    batt = n_battery_replacements * system.solve(bd).score(category) if bd and n_battery_replacements else 0.0
    stages = {"production": production_kg, "distribution": distribution, "use": float(use_y.sum()), "maintenance": maint,
              "battery_replacement": batt, "end_of_life": eol}
    total = sum(stages.values())
    d = annual_km(u.lifetime_km, u.lifetime_years)
    # per-km stages (maintenance, battery replacement) are spread over the years with the km
    per_km_extra = (maint + batt) / u.lifetime_km
    km, cum = cumulative_curve(production_kg + distribution, d, use_y + d * per_km_extra, eol)
    return {"stages": stages, "total": total, "g_per_km": total / u.lifetime_km * 1000.0, "km": km, "cumulative": cum}
