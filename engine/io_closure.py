"""N5: spend-based input-output closure of the truncated supply chain (Round 1 PDF Table 3 'Stretch'; refs [19] Suh
et al. 2004 tiered hybrid, [20] EXIOBASE 3).

The process model holds the materials, parts, electricity, fuels and freight of a car. What it truncates (services,
machinery and other capital goods, packaging, construction, at every tier) is closed with EXIOBASE India:

    T = p_basic x [ (1 - s_b) x dm_vehicle + s_b x dm_battery ]          kg CO2e per vehicle

    p_basic   ex-showroom price (Mumbai, average of the observations in data/prices/vehicle_prices_mumbai.csv)
              / (1 + GST) x (1 - dealer margin) / INR per EUR (2024)  ~ the producer price at basic prices
    dm        m - m_cov: total minus covered-paths intensity of India's 'Motor vehicles (34)' and, for the traction
              battery, 'Electrical machinery n.e.c. (31)' (ingestion/etl/exiobase.py, A-N5-03)
    s_b       battery pack share of the BEV's value, 35-45 % (IEEFA 2026 Fig. 1, JMK Research); 0 otherwise

Off by default (scenario io_closure = false): the spend-based estimate scales with price, so a dearer car of equal
mass gets a larger closure; it is reported as an option and a range, not folded into the headline result.

Assumptions register:
  A-N5-04  Price = mean of the Mumbai ex-showroom observations of the modelled variant (official maker pages and a
           secondary team survey, 9 Dec 2026, data/prices); the spread of the observations is sampled triangular
           (min, mean, max). Prices change over time: update the CSV and rerun; nothing else changes.
  A-N5-05  Basic price = ex-showroom / (1 + GST) x (1 - dealer margin) / 90.5274 INR per EUR. GST from 22 Sep 2025
           (PIB): 18 % small cars (petrol <= 1,200 cc, < 4 m: Dzire), 40 % other cars and hybrids taxed as petrol
           (City e:HEV, 4.58 m), 5 % EVs; no cess. Dealer margin triangular(3, 4, 6) % (no published Indian average
           found). INR per EUR = RBI Handbook Table 135, 2024 calendar-year average, the EXIOBASE price year; Dec 2026
           prices are used for 2024 without deflation, sampled x triangular(0.9, 1.0, 1.1).
  A-N5-06  The car is priced with India's average 'Motor vehicles (34)' purchase structure (an ICE-dominated mix).
           For a BEV, the battery pack's share of value s_b ~ triangular(0.35, 0.40, 0.45) is priced with
           'Electrical machinery n.e.c. (31)', the EXIOBASE product that holds accumulators. Cross-check: the
           industry's purchases are 0.785 EUR per EUR of output, ICRA (2020) puts raw material at ~80 % of the
           ex-factory price.
"""
from __future__ import annotations

import csv
from functools import cache
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PRICES = ROOT / "data" / "prices" / "vehicle_prices_mumbai.csv"
MULT = ROOT / "data" / "processed" / "exiobase2024_in_multipliers.csv"
INR_PER_EUR_2024 = 90.5274                     # RBI Handbook of Statistics, Table 135, calendar 2024 average
GST = {"BEV": 0.05, "small": 0.18, "other": 0.40}   # PIB, GST 2.0, from 22 Sep 2025
SMALL_CARS = {"compact-dzire-petrol", "compact-dzire-cng"}   # 1,197 cc petrol, 3,995 mm
DEALER = (0.03, 0.04, 0.06)
PRICE_YEAR = (0.9, 1.0, 1.1)
BATTERY_SHARE = (0.35, 0.40, 0.45)             # IEEFA 2026 Fig. 1 (JMK Research)
MV = "Motor vehicles, trailers and semi-trailers (34)"
BAT = "Electrical machinery and apparatus n.e.c. (31)"


@cache
def prices() -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}
    with open(PRICES, newline="") as f:
        for r in csv.DictReader(f):
            out.setdefault(r["vehicle_id"], []).append(float(r["price_inr"]))
    return out


@cache
def truncated_intensity() -> dict[str, float]:
    """kg CO2e per EUR that the process model truncates, for the two products used."""
    out = {}
    with open(MULT, newline="") as f:
        for r in csv.DictReader(f):
            if r["product"] in (MV, BAT):
                out[r["product"]] = float(r["total_kgco2e_per_eur"]) - float(r["covered_paths_kgco2e_per_eur"])
    return out


def gst(vehicle_id: str, powertrain: str) -> float:
    if powertrain == "BEV":
        return GST["BEV"]
    return GST["small"] if vehicle_id in SMALL_CARS else GST["other"]


def available(vehicle_id: str) -> bool:
    return vehicle_id in prices()


def _tri(name: str, lo: float, mode: float, hi: float, n: int, seed: int) -> np.ndarray:
    from engine.uncertainty import _rng, triangular
    if n == 1 or lo == hi:
        return np.full(n, mode)
    return triangular(_rng(seed, f"n5:{name}").random(n), lo, mode, hi)


def closure(vehicle_id: str, powertrain: str, n: int = 1, seed: int = 42) -> dict:
    """kg CO2e per vehicle (arrays of n runs; n = 1: the modes) and the inputs used."""
    obs = prices().get(vehicle_id)
    if not obs:
        raise ValueError(f"no price for {vehicle_id} in {PRICES.name}: N5 needs one (A-N5-04)")
    p = _tri("price", min(obs), float(np.mean(obs)), max(obs), n, seed)
    margin = _tri("dealer", *DEALER, n, seed)
    year = _tri("price_year", *PRICE_YEAR, n, seed)
    g = gst(vehicle_id, powertrain)
    basic_eur = p / (1 + g) * (1 - margin) / INR_PER_EUR_2024 * year
    dm = truncated_intensity()
    s_b = _tri("battery_share", *BATTERY_SHARE, n, seed) if powertrain == "BEV" else np.zeros(n)
    total = basic_eur * ((1 - s_b) * dm[MV] + s_b * dm[BAT])
    return {"total": total, "basic_price_eur": basic_eur, "price_inr": float(np.mean(obs)), "n_prices": len(obs),
            "gst": g, "dm_vehicle": dm[MV], "dm_battery": dm[BAT]}
