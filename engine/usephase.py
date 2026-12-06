"""Use-phase models, exactly as in Round 1 PDF §4.3.

BEV, Eq. (1), for a vehicle registered in state s in year y0:

    GHG_use^BEV = sum_{y=y0}^{y0+L-1}  d_y * e_lab * rho(c,u) / eta_ch
                  * sum_h  w_h * EF_{s,y} * pi_{h,y} / (1 - lambda_{s,y})

  d_y        km driven in year y
  e_lab      AIS-039 energy use measured at the wall socket (kWh/km) -> eta_ch = 1
             unless the input is battery-to-wheel
  rho        real-world factor for climate zone and usage (ICCT India review)
  w_h        charging profile (sums to 1 over h)
  EF_{s,y}   state consumption-based grid factor (kg CO2e/kWh)
  pi_{h,y}   national time-of-day profile (multiplier on EF)
  lambda_s,y T&D loss (fraction)

ICE / CNG / hybrids:

    GHG_use^ICE = sum_y d_y * FC * rho * [ (1-b) WTW_fossil + b WTW_bio,p ]
                  (+ tailpipe CH4/N2O and CNG methane slip per km)

  FC         lab fuel consumption (MJ/km)
  b          ethanol energy share (~0.14 for E20; 0 for CNG/diesel)
  WTW        well-to-wheel factors in kg CO2e/MJ for the fossil fuel and the
             bio pathway p (maize, FCI rice, cane juice, molasses), LUC optional

All arguments are plain numbers / arrays so the Monte Carlo and Sobol code can call these
functions vectorised. No default numbers live here: defaults come from the assumptions
register via the database.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

HOURS = 24


def annual_km(lifetime_km: float, lifetime_years: int, profile: Sequence[float] | None = None) -> np.ndarray:
    """d_y for y = y0..y0+L-1. Uniform by default; `profile` gives relative weights per year."""
    if lifetime_years <= 0:
        raise ValueError("lifetime_years must be positive")
    w = np.ones(lifetime_years) if profile is None else np.asarray(profile, dtype=float)
    if w.shape != (lifetime_years,):
        raise ValueError("profile length must equal lifetime_years")
    return lifetime_km * w / w.sum()


def _check_profile(w: np.ndarray, name: str) -> None:
    if w.shape != (HOURS,):
        raise ValueError(f"{name} must have 24 hourly values")
    if not np.isclose(w.sum(), 1.0, atol=1e-6):
        raise ValueError(f"{name} must sum to 1 (got {w.sum():.6f})")


def bev_use_ghg(
    d_y: np.ndarray,          # (L,) km per year
    e_lab: float,             # kWh/km wall socket
    rho: float,               # real-world factor
    w_h: np.ndarray,          # (24,) charging profile
    ef_sy: np.ndarray,        # (L,) kg CO2e/kWh for state s, each year
    pi_hy: np.ndarray,        # (L, 24) time-of-day multipliers
    lambda_sy: np.ndarray,    # (L,) T&D loss fraction
    eta_ch: float = 1.0,
) -> float:
    """Eq. (1). Returns kg CO2e over the vehicle life."""
    d_y, ef_sy, lambda_sy = (np.asarray(a, dtype=float) for a in (d_y, ef_sy, lambda_sy))
    w_h, pi_hy = np.asarray(w_h, dtype=float), np.asarray(pi_hy, dtype=float)
    L = d_y.shape[0]
    _check_profile(w_h, "w_h")
    if ef_sy.shape != (L,) or lambda_sy.shape != (L,) or pi_hy.shape != (L, HOURS):
        raise ValueError("ef_sy, lambda_sy must be (L,), pi_hy must be (L, 24)")
    if np.any((lambda_sy < 0) | (lambda_sy >= 1)):
        raise ValueError("lambda must be in [0, 1)")
    if eta_ch <= 0 or eta_ch > 1:
        raise ValueError("eta_ch must be in (0, 1]")
    # inner sum over hours, per year: sum_h w_h * EF_{s,y} * pi_{h,y} / (1 - lambda_{s,y})
    inner = (pi_hy @ w_h) * ef_sy / (1.0 - lambda_sy)
    return float(np.sum(d_y * e_lab * rho / eta_ch * inner))


@dataclass(frozen=True)
class FuelPathway:
    wtw_fossil: float             # kg CO2e/MJ, fossil part (petrol, diesel, CNG by source)
    wtw_bio: float = 0.0          # kg CO2e/MJ, bio pathway p (ethanol feedstock, CBG), incl. LUC if toggled
    bio_energy_share: float = 0.0 # b
    tailpipe_non_co2: float = 0.0 # kg CO2e/km: CH4 + N2O (+ CNG methane slip at tailpipe)


def ice_use_ghg(d_y: np.ndarray, fc_mj_per_km: float, rho: float, fuel: FuelPathway) -> float:
    """ICE / CNG / strong-hybrid use phase. Returns kg CO2e over the vehicle life."""
    d = np.asarray(d_y, dtype=float)
    b = fuel.bio_energy_share
    if not 0.0 <= b <= 1.0:
        raise ValueError("bio_energy_share must be in [0, 1]")
    per_km = fc_mj_per_km * rho * ((1 - b) * fuel.wtw_fossil + b * fuel.wtw_bio) + fuel.tailpipe_non_co2
    return float(d.sum() * per_km)


def cumulative_curve(upfront: float, d_y: np.ndarray, annual_use: np.ndarray, eol: float = 0.0):
    """Cumulative kg CO2e vs km for the break-even chart: production at km 0, use added
    year by year, EoL at the end. Returns (km, kgCO2e) arrays of length L+1."""
    d = np.asarray(d_y, dtype=float)
    use = np.asarray(annual_use, dtype=float)
    km = np.concatenate([[0.0], np.cumsum(d)])
    ghg = np.concatenate([[upfront], upfront + np.cumsum(use)])
    ghg[-1] += eol
    return km, ghg


def breakeven_km(km: np.ndarray, ghg_a: np.ndarray, ghg_b: np.ndarray) -> float | None:
    """km after which A's cumulative emissions stay below B's until end of life
    ("A is lower after about X km", PDF §3), by linear interpolation.
    None if A is not lower at end of life; 0 if A is lower over the whole life."""
    diff = np.asarray(ghg_a, dtype=float) - np.asarray(ghg_b, dtype=float)
    if diff[-1] >= 0:
        return None
    for i in range(len(diff) - 1, 0, -1):      # last crossing from >= 0 to < 0
        if diff[i] < 0 <= diff[i - 1]:
            t = diff[i - 1] / (diff[i - 1] - diff[i])
            return float(km[i - 1] + t * (km[i] - km[i - 1]))
    return 0.0
