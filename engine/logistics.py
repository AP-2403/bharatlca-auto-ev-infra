"""Logistics stage: inbound parts, distribution to the dealer and import shipping (Round 1 PDF Table 4, logistics
"Full": road and rail plus distribution to the dealer; coastal and import shipping as representative). Reported as
the contract stage 'distribution' (kg CO2e per vehicle).

Gap-filling order (A-M-23 style):
  level 1  the OEM's own disclosure: Scope 3 Category 4 (upstream transport and distribution, GLEC framework) per
           vehicle dispatched. Maruti Suzuki FY 2025-26: 522,056 t CO2e (integrated report p.68) over 2,316,592
           vehicles dispatched (613,897 by rail = 26.5 %, p.38/p.72) = 225 kg CO2e per vehicle.
  level 4  bottom-up from Indian factors, for OEMs without a disclosure:
             inbound   m_vehicle x D_in x EF_road                         (parts and materials to the plant, road)
             outbound  (1 - r) x D_out x EF_carrier + r x D_out x m_vehicle x EF_rail     (plant to dealer)
           EF_road    TERI (2024) payload-adjusted specific emission factors of three surveyed truck operators,
                      30.05 / 34.79 / 38.89 g CO2/t-km (PDF p.71), x 1.225 well-to-wheel (TERI's own diesel factors,
                      3.24 kg CO2e/L EN 16258 vs 2.6444 kg CO2/L, p.68)
           EF_carrier India GHG Program HDV (>12 t) 0.7375 kg CO2/km (road paper, PDF p.12) x 1.225, shared by the
                      7.06 cars of a car-carrier trip (Maruti: 613,897 cars by rail replaced 87,000 truck trips, p.73)
           EF_rail    India GHG Program rail freight 0.00996 kg CO2/t-km (2014-15, rail paper p.7)
  always   imported cells (cell_origin imported_cells or domestic assembly of imported materials): m_pack x D_sea x
           EF_sea, GREET 2025 Marine_Trip bulk carrier 35-60k DWT, 145,910 kg CO2e WTW per trip of 72.17 Mt-km =
           2.02 g CO2e/t-km.

Assumptions register:
  A-L-01  The OEM's Scope 3 Category 4 total is shared equally by every vehicle dispatched (no mass or distance
          allocation); vehicles dispatched = rail dispatches / rail share. Range +-20 % (allocation and the GLEC
          method update of FY 2025-26, p.73 note).
  A-L-02  Road freight factor: the TERI payload-adjusted factors span 30-39 g CO2/t-km; sampled triangular
          (30.05, 34.79, 38.89). The unadjusted survey means (1.27 g, median 0.73 g per t-km) are not used: TERI
          itself calls them overestimates of t-km (p.69-71). Well-to-wheel uplift 1.225 from TERI's fuel factors.
  A-L-03  Distances have no Indian survey value: inbound D_in triangular(100, 400, 1000) km (suppliers mostly in
          the OEM's cluster; steel and aluminium from mills up to ~1,000 km); outbound D_out triangular(300, 800,
          1300) km. The upper end is Maruti's implied rail haul: 92,000 t CO2e avoided over 613,897 rail cars is
          150 kg per car, which at the car-carrier minus rail factor (0.128 - 0.012 kg/car-km) is ~1,270 km.
  A-L-04  Rail share r: Maruti 26.5 % (FY 2025-26); other OEMs 0 (no in-plant siding disclosed). The rail factor is
          the network average (electric and diesel traction, CO2 only, 2014-15) applied to the car's own mass.
  A-L-05  Import shipping: cells (or their materials) for imported_cells and domestic_assembly_imported_materials
          travel D_sea triangular(5000, 7000, 9000) km (China-India ports via Singapore ~3,800 nm). GREET's bulk
          carrier is a lower bound for container freight: sampled x triangular(1, 1, 5). Domestic_2030 cells: 0.
          Port-to-plant road legs are inside D_in. Strong-hybrid packs are always imported (A-B-10).
  A-L-06  Return trips: inside TERI's operator factors (fleet fuel over loaded t-km); the car-carrier per-km factor
          is a loaded-trip factor, so empty return legs of car carriers are not counted (understates outbound).
  A-L-07  Logistics is sampled in Monte Carlo (the triangulars above) but held at its modes in the Sobol model
          (engine/sensitivity.py): under 1 % of any car's life cycle, it cannot rank among the first-order indices.
"""
from __future__ import annotations

import numpy as np

MSIL_CAT4_T = 522_056.0                    # t CO2e, FY 2025-26, MSIL IR p.68 (Scope 3.4)
MSIL_RAIL_CARS = 613_897.0                 # p.72
MSIL_RAIL_SHARE = 0.265                    # p.25 / p.38
MSIL_PER_VEHICLE = MSIL_CAT4_T * 1000.0 / (MSIL_RAIL_CARS / MSIL_RAIL_SHARE)      # 225.4 kg CO2e

WTW = 3.24 / 2.6444                        # TERI p.68 (EN 16258) -> 1.225
ROAD_G_TKM = (30.05, 34.79, 38.89)        # TERI p.71, g CO2/t-km
HDV_KG_KM = 0.7375                         # India GHGP road paper p.12
CARS_PER_TRIP = MSIL_RAIL_CARS / 87_000.0  # 7.06, MSIL p.73
RAIL_KG_TKM = 0.00996                      # India GHGP rail paper p.7
SEA_KG_TKM = 145_910.1461 / 72.1678e6      # GREET 2025 Marine_Trip, 2.02 g CO2e/t-km
D_IN = (100.0, 400.0, 1000.0)
D_OUT = (300.0, 800.0, 1300.0)
D_SEA = (5000.0, 7000.0, 9000.0)
SEA_CONTAINER = (1.0, 1.0, 5.0)
RAIL_SHARE = {"msil": MSIL_RAIL_SHARE}
DISCLOSED = {"msil": MSIL_PER_VEHICLE}     # level 1, kg CO2e per vehicle (A-L-01)
IMPORTED = ("imported_cells", "domestic_assembly_imported_materials")
BATTERY_COMPONENTS = ("battery-pack", "cells")


def _tri(name: str, lo: float, mode: float, hi: float, n: int, seed: int) -> np.ndarray:
    from engine.uncertainty import _rng, triangular
    if n == 1:
        return np.array([mode])
    return triangular(_rng(seed, f"logistics:{name}").random(n), lo, mode, hi)


def masses(bom: list[dict]) -> tuple[float, float]:
    """(vehicle t, traction battery pack t) from the BOM."""
    m = sum(float(b.get("mass_kg") or 0.0) for b in bom) / 1000.0
    pack = sum(float(b.get("mass_kg") or 0.0) for b in bom if b.get("component") in BATTERY_COMPONENTS) / 1000.0
    return m, pack


def distribution(oem: str | None, bom: list[dict], cell_origin: str = "imported_cells", n: int = 1,
                 seed: int = 42, per_trip: float = CARS_PER_TRIP) -> dict:
    """kg CO2e per vehicle as arrays of n runs (n = 1: the modes), by part, with the gap-filling level."""
    m, pack = masses(bom)
    out: dict[str, np.ndarray] = {}
    if oem in DISCLOSED:
        level = 1
        out["oem_disclosure"] = DISCLOSED[oem] * _tri(f"oem:{oem}", 0.8, 1.0, 1.2, n, seed)
    else:
        level = 4
        ef_road = _tri("road", *ROAD_G_TKM, n, seed) / 1000.0 * WTW
        d_in, d_out = _tri("d_in", *D_IN, n, seed), _tri("d_out", *D_OUT, n, seed)
        r = RAIL_SHARE.get(oem or "", 0.0)
        carrier = HDV_KG_KM * WTW / per_trip
        out["inbound"] = m * d_in * ef_road
        out["outbound"] = d_out * ((1 - r) * carrier + r * m * RAIL_KG_TKM)
    if pack and cell_origin in IMPORTED:
        out["import_shipping"] = pack * _tri("d_sea", *D_SEA, n, seed) * SEA_KG_TKM \
            * _tri("sea_container", *SEA_CONTAINER, n, seed)
    total = sum(out.values()) if out else np.zeros(n)
    return {"total": np.broadcast_to(total, (n,)).astype(float), "parts": out, "level": level}
