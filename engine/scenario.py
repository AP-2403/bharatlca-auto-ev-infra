"""Scenario -> use-phase inputs (API contract schema 'Scenario'; Round 1 PDF §4.3 "Key default assumptions (all
adjustable)"). Reads the N1 grid layer (data/processed, Parquet) and the N2 fuel pathways; defaults and their
assumptions are in engine/lifecycle.py (A-U-01..09) and validation/cs_a_lifecycle.py (A-U-10..12).

Scenario fields used here: state, purchase_year, grid_scenario, grid_basis, charging_profile, lifetime_years,
lifetime_km, real_world_factor, e20_feedstock, include_luc, cng_source. eol_mode is applied by engine/eol.py (N7),
cell_origin by engine/battery.py (CS-B), recycled_content by engine/recycled.py (null = BWMR battery minimum),
io_closure by engine/io_closure.py (N5, off by default).

A-U-13  cng_source 'cbg' = 100 % CBG; 'mix' = PPAC FY 2025-26 domestic/LNG split with CBG 0 (A-U-05).
A-N1-15 Grid pedigree (BEV use-stage data-quality badge): reliability 2 (CEA verified station data; the consumption
        attribution is our calculation, A-N1-02), completeness 2 (utility stations; captive plants enter only via
        the pool, A-N1-04), geographic 2 (imports at the national pool mix), technological 1, and temporal by the
        Ciroth et al. (2016) bands on the distance from the FY 2025-26 base year (< 3 y: 1, < 6: 2, < 10: 3,
        < 15: 4, else 5), weighted by each year's use-phase emissions. Proxy share = the GREET coal-upstream part
        of the life-cycle multiplier (A-U-03), (m - 1) / m.
A-U-20  GHG split (PDF §4.1 "fossil, biogenic and land-use GHGs separately"): land use = ethanol ILUC and LCI
        co2-luc-air; biogenic = biogenic CH4 (CBG slip, LCI ch4-biogenic-air); fossil = the rest, including N2O and
        F-gases (PEF 'climate change - fossil' convention) and all grid electricity (the CEA factors count the CO2
        of fossil-fuel stations; renewables, biomass included, enter at zero). Biogenic CO2 uptake and release net
        to 0.
A-U-14  e20_feedstock 'molasses' = C-heavy molasses (= B-heavy value, A-N2-03); a single feedstock replaces the
        PPAC mix for the whole ethanol share.
"""
from __future__ import annotations

from collections.abc import Callable
from functools import cache
from pathlib import Path

import numpy as np
import pandas as pd

from engine.lifecycle import LIFETIME_KM, LIFETIME_YEARS, PT_CLASS, RHO, UseInputs
from engine.memo import shared_cache
from engine.usephase import FuelPathway
from grid import store

PROCESSED = Path(__file__).resolve().parents[1] / "data" / "processed"
E20_VOL = 0.20
MJ_PER_L_E20 = E20_VOL * 21.0 + (1 - E20_VOL) * 32.0        # RED II Annex III, as fuels/e20.py
DEFAULTS = {"grid_scenario": "planned", "grid_basis": "consumption", "charging_profile": "home_night",
            "lifetime_years": LIFETIME_YEARS, "lifetime_km": LIFETIME_KM, "real_world_factor": None,
            "e20_feedstock": "mix", "include_luc": True, "cng_source": "mix", "eol_mode": "cutoff",
            "cell_origin": "imported_cells", "recycled_content": None, "functional_unit": "vehicle_km",
            "io_closure": False}
FEEDSTOCK = {"maize": "maize", "fci_rice": "fci_rice", "cane_juice": "cane_juice", "molasses": "c_heavy_molasses"}


def resolve(scenario: dict) -> dict:
    """Scenario with defaults filled in; rejects options whose model is not built yet."""
    s = DEFAULTS | {k: v for k, v in scenario.items() if v is not None or k in ("real_world_factor", "recycled_content")}
    for k in ("state", "purchase_year"):
        if k not in s:
            raise ValueError(f"scenario.{k} is required")
    if s["eol_mode"] not in ("cutoff", "cff"):
        raise ValueError("eol_mode must be 'cutoff' or 'cff'")
    from engine.battery import ORIGINS
    if s["cell_origin"] not in ORIGINS:
        raise ValueError(f"cell_origin must be one of {ORIGINS}")
    if s["recycled_content"] is not None and not 0.0 <= float(s["recycled_content"]) <= 1.0:
        raise ValueError("recycled_content must be between 0 and 1")
    return s


def _released_grid(table: str) -> pd.DataFrame:
    """Rows of released grid contributions (PDF §5 step 5, ingestion/contribute.py), in release order."""
    from ingestion.contribute import released_payloads
    rows = []
    for p in released_payloads("grid"):
        for r in p.get(table, []):
            rows.append(r | {"source_id": p["source_id"]})
    return pd.DataFrame(rows)


@shared_cache                 # one table for every request (also part of the compare-reuse key, api/service.py)
def grid_table() -> pd.DataFrame:
    g = store.table("grid_state_year", PROCESSED)
    add = _released_grid("state_year")
    if add.empty:
        return g
    from integration import geo
    add["state_code"] = add["state_code"].map(geo.normalise)
    return pd.concat([g, add[[c for c in add.columns if c in g.columns]]], ignore_index=True)


@cache
def tod_pi() -> np.ndarray:
    """National ToD profile; a released contribution with a later year replaces the base-year shape (A-N1-11)."""
    add = _released_grid("tod_profile")
    if not add.empty:
        latest = add[add["year"] == add["year"].max()].drop_duplicates("hour", keep="last")
        return latest.sort_values("hour")["pi"].to_numpy(float)
    return store.query("SELECT pi FROM tod_profile ORDER BY hour", root=PROCESSED)["pi"].to_numpy(float)


@cache
def charging(profile: str) -> np.ndarray:
    w = store.table("charging_profile", PROCESSED)
    add = _released_grid("charging_profile")
    if not add.empty:
        w = pd.concat([w[~w["profile"].isin(set(add["profile"]))], add[["profile", "hour", "w"]]], ignore_index=True)
    w = w[w["profile"] == profile].sort_values("hour")["w"].to_numpy(float)
    if w.shape != (24,):
        raise ValueError(f"unknown charging profile {profile!r}")
    return w


@cache
def grid_lc() -> float:
    """A-U-03: life-cycle multiplier on the station-CO2 grid factor."""
    from ingestion.etl import greet_ethanol
    if greet_ethanol.FACTORS.exists():                # written by the ETL (greet_ethanol.main); tested equal
        f = pd.read_parquet(greet_ethanol.FACTORS).iloc[0].to_dict()
    else:
        f = greet_ethanol.fuel_factors()
    return float(f["coal_in"] / f["coal_co2_in"])


GRID_BASE_YEAR = 2025


def grid_temporal(year: int) -> int:
    d = abs(year - GRID_BASE_YEAR)
    return 1 if d < 3 else 2 if d < 6 else 3 if d < 10 else 4 if d < 15 else 5


def grid_dq(state: str, scenario: str, y0: int, annual_use: np.ndarray) -> dict:
    """A-N1-15: DQBadge of the BEV use stage."""
    ys = np.arange(y0, y0 + len(annual_use))
    w = np.abs(np.asarray(annual_use, dtype=float))
    w = w / w.sum() if w.sum() else np.full(len(ys), 1 / len(ys))
    dqi = float(sum(wi * (2 + 2 + grid_temporal(int(y)) + 2 + 1) / 5 for wi, y in zip(w, ys, strict=True)))
    g = grid_table()
    syn = bool(g[(g["state_code"] == state) & (g["scenario"] == scenario) & g["year"].isin(ys)]["is_synthetic"].any())
    m = grid_lc()
    return {"mean_dqi": dqi, "proxy_share": (m - 1) / m, "synthetic": syn, "gapfill_max": 4}


def grid_series(state: str, scenario: str, y0: int, years: int, basis: str = "consumption") -> tuple[np.ndarray, np.ndarray]:
    g = grid_table()
    s = g[(g["state_code"] == state) & (g["scenario"] == scenario)].set_index("year")
    if s.empty:
        raise KeyError(f"no grid factors for state {state!r}, scenario {scenario!r}")
    ys = list(range(y0, y0 + years))
    missing = sorted(set(ys) - set(s.index))
    if missing:
        raise KeyError(f"{state} {scenario}: no grid factor for years {missing[0]}-{missing[-1]}")
    return s.loc[ys, f"ef_{basis}"].to_numpy(float), s.loc[ys, "td_loss"].to_numpy(float)


@cache
def _ppac_mix() -> tuple[tuple[str, float], ...]:
    from fuels import e20
    return tuple(e20.ppac_mix("2024-25").items())


@cache
def _lng_share() -> float:
    from ingestion.etl import ppac
    return float(ppac.read_gas_balance().set_index("fy").loc["2025-26", "lng_share"])


@cache
def e20_pathway(feedstock: str = "mix", luc: bool = True) -> tuple[FuelPathway, float]:
    """(FuelPathway, blend g CO2e/MJ) for E20 (A-U-04, A-U-14)."""
    from fuels import e20
    mix = _mix(feedstock)
    b = e20.blend(E20_VOL, mix, luc=luc)
    return FuelPathway(b.ci_petrol / 1000, b.ci_ethanol / 1000, b.ethanol_energy_share), b.ci_blend


_CNG_SOURCE = {"mix": lambda: (_lng_share(), 0.0), "domestic": lambda: (0.0, 0.0), "lng": lambda: (1.0, 0.0),
               "cbg": lambda: (0.0, 1.0)}


@cache
def cng_pathway(source: str = "mix") -> tuple[FuelPathway, float]:
    """(FuelPathway, g CO2e/MJ) for CNG (A-U-05, A-U-13)."""
    from fuels import cng
    lng, cbg = _CNG_SOURCE[source]()
    ci = cng.cng_ci(lng, cbg)
    return FuelPathway(ci / 1000), ci


@cache
def diesel_pathway() -> tuple[FuelPathway, float]:
    """(FuelPathway, g CO2e/MJ) for diesel, B0 (A-N2-15)."""
    from fuels import diesel
    ci = diesel.diesel_ci()
    return FuelPathway(ci / 1000), ci


def _diesel_ci(df: pd.DataFrame) -> float:
    from fuels import diesel
    return diesel.diesel_ci(df)


def _mix(feedstock: str) -> dict[str, float]:
    return dict(_ppac_mix()) if feedstock == "mix" else {FEEDSTOCK[feedstock]: 1.0}


@cache
def _e20_ci_fn(feedstock: str, luc: bool) -> Callable[[pd.DataFrame], float]:
    from fuels import e20
    mix = _mix(feedstock)
    return lambda df: e20.blend(E20_VOL, mix, luc=luc, df=df).ci_blend


@cache
def _cng_ci_fn(source: str) -> Callable[[pd.DataFrame], float]:
    from fuels import cng
    lng, cbg = _CNG_SOURCE[source]()
    return lambda df: cng.cng_ci(lng, cbg, df=df)


def fuel_ci_fn(vehicle: dict, scenario: dict) -> Callable[[pd.DataFrame], float] | None:
    """g CO2e/MJ of the vehicle's fuel as a function of the pathways table (for Monte Carlo, engine/uncertainty.py);
    None for a BEV. At the unperturbed table it equals the FuelPathway used by use_inputs (tested). One function
    object per pathway option, so its linearisation is cached (engine.uncertainty.fuel_terms)."""
    s = resolve(scenario)
    if vehicle["powertrain"] in ("petrol-E20", "strong-hybrid"):
        return _e20_ci_fn(s["e20_feedstock"], bool(s["include_luc"]))
    if vehicle["powertrain"] == "CNG":
        return _cng_ci_fn(s["cng_source"])
    if vehicle["powertrain"] == "diesel":
        return _diesel_ci
    return None


def use_gas_shares(vehicle: dict, scenario: dict) -> dict[str, float]:
    """Shares of the use-phase fuel intensity that are land-use change (ethanol ILUC, A-N2-01) and biogenic methane
    (CBG slip, A-N2-14); the rest is fossil. BEV electricity: all fossil (A-U-20)."""
    s = resolve(scenario)
    if vehicle["powertrain"] in ("petrol-E20", "strong-hybrid"):
        ci = e20_pathway(s["e20_feedstock"], bool(s["include_luc"]))[1]
        luc = ci - e20_pathway(s["e20_feedstock"], False)[1] if s["include_luc"] else 0.0
        return {"land_use": luc / ci, "biogenic": 0.0}
    if vehicle["powertrain"] == "CNG":
        from fuels import cng
        _, cbg = _CNG_SOURCE[s["cng_source"]]()
        return {"land_use": 0.0, "biogenic": cng.biogenic_slip_g_per_mj(cbg) / cng_pathway(s["cng_source"])[1]}
    return {"land_use": 0.0, "biogenic": 0.0}


def use_inputs(vehicle: dict, scenario: dict) -> UseInputs:
    s = resolve(scenario)
    cls = PT_CLASS[vehicle["powertrain"]]
    u = UseInputs(lifetime_km=float(s["lifetime_km"]), lifetime_years=int(s["lifetime_years"]),
                  rho=RHO[cls] if s["real_world_factor"] is None else float(s["real_world_factor"]))
    if vehicle["powertrain"] == "BEV":
        u.ef_sy, u.lambda_sy = grid_series(s["state"], s["grid_scenario"], int(s["purchase_year"]), u.lifetime_years,
                                           s["grid_basis"])
        u.pi_h, u.w_h, u.grid_lc = tod_pi(), charging(s["charging_profile"]), grid_lc()
    elif vehicle["powertrain"] in ("petrol-E20", "strong-hybrid"):
        u.mj_per_l_or_kg, u.fuel = MJ_PER_L_E20, e20_pathway(s["e20_feedstock"], bool(s["include_luc"]))[0]
    elif vehicle["powertrain"] == "CNG":
        from fuels.cng import LHV_CH4_MJ_PER_KG
        u.mj_per_l_or_kg, u.fuel = LHV_CH4_MJ_PER_KG, cng_pathway(s["cng_source"])[0]
    elif vehicle["powertrain"] == "diesel":
        from fuels.diesel import LHV_DIESEL_MJ_L
        u.mj_per_l_or_kg, u.fuel = LHV_DIESEL_MJ_L, diesel_pathway()[0]
    else:
        raise NotImplementedError(f"powertrain {vehicle['powertrain']!r} has no fuel pathway yet")
    return u
