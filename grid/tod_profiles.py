"""N1 time-of-day layer: national ToD profile pi_h and charging profiles w_h (Eq. (1), Round 1 PDF Table 3:
"time-of-day charging profiles (home night, workplace solar-noon, depot)").

pi_h (national, relative):
  1. For every 15-min slot of the four seasonal days (Grid-India NLDC SCADA):
       EF_t = (THERMAL_t * EF_coal+lignite + GAS_t * EF_gas + STORAGE_t * EF_day) / GEN_t
     with fuel factors from the CEA CO2 Baseline Database v22, FY 2025-26 (station CO2 / net gen);
     nuclear, wind, solar, hydro and 'others' (mainly biomass) count as zero direct CO2.
     Storage discharge is charged at the day's mean factor (it shifts energy, A-N1-12).
  2. Hourly means; pi_h,d = EF_h,d / (generation-weighted daily mean EF_d).
  3. pi_h = equal-weight mean over the four seasons, renormalised so that the generation-weighted
     mean over 24 h is exactly 1 (contract: grid.schema.json). Then EF_s,y * pi_h keeps the annual
     state factor as the average.

w_h (charging profiles, design assumptions A-N1-13; each sums to 1):
  home_night            22:00-06:00 uniform
  workplace_solar_noon  10:00-16:00 uniform
  depot                 70% overnight 22:00-06:00, 30% midday 12:00-16:00 (shift top-ups)

A-N1-12  Storage (pumped hydro, batteries) discharge is charged at the day's generation-weighted mean factor:
         storage shifts energy in time, and the charging source is not metered per slot.
A-N1-13  Charging profiles are design assumptions (no Indian metered charging data loaded): home_night
         22:00-06:00 uniform, workplace_solar_noon 10:00-16:00 uniform, depot 70 % overnight / 30 % midday.
A-N1-11  The base-year shape is used for every future year (pi_h,y = pi_h). More solar would deepen
         the noon dip, so this is conservative for solar-noon charging.

Run:  python -m grid.tod_profiles  -> data/processed/tod_profile.parquet, charging_profile.parquet
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ingestion.etl import cea_baseline, grid_india_psp

ZERO_CO2 = ["NUCLEAR", "WIND", "SOLAR", "HYDRO", "OTHERS"]


def fuel_factors(stations: pd.DataFrame, fy: str = "2025-26") -> dict[str, float]:
    s = stations[(stations["fy"] == fy) & (stations["type"] == "THERMAL")]
    g = s.groupby("fuel")[["net_gen_gwh", "co2_t"]].sum()
    coal = g.loc[g.index.isin(["COAL", "LIGN"])].sum()
    gas = g.loc["GAS"]
    return {"THERMAL": coal.co2_t / coal.net_gen_gwh / 1000.0, "GAS": gas.co2_t / gas.net_gen_gwh / 1000.0}


def slot_factors(ts: pd.DataFrame, ef: dict[str, float]) -> pd.DataFrame:
    d = ts.copy()
    fossil_co2 = d["THERMAL"] * ef["THERMAL"] + d["GAS"] * ef["GAS"]
    gen_no_storage = d[ZERO_CO2 + ["THERMAL", "GAS"]].sum(axis=1)
    day_ef = (fossil_co2.groupby(d["day"]).transform("sum") / gen_no_storage.groupby(d["day"]).transform("sum"))
    d["gen"] = gen_no_storage + d["STORAGE"]
    d["ef"] = (fossil_co2 + d["STORAGE"] * day_ef) / d["gen"]
    return d


def pi_profile(ts: pd.DataFrame, ef: dict[str, float]) -> pd.DataFrame:
    d = slot_factors(ts, ef)
    d["co2"] = d["ef"] * d["gen"] / 4.0                       # t per 15-min slot (gen in MW)
    d["mwh"] = d["gen"] / 4.0
    h = d.groupby(["day", "hour"])[["co2", "mwh"]].sum().rename(columns={"mwh": "gen"})   # per hour: t, MWh
    h["ef"] = h["co2"] / h["gen"]
    day_mean = h.groupby(level="day")["co2"].sum() / h.groupby(level="day")["gen"].sum()
    h["pi_day"] = h["ef"] / h.index.get_level_values("day").map(day_mean).values
    pi = h["pi_day"].groupby(level="hour").mean()
    gen = h["gen"].groupby(level="hour").mean()
    pi = pi / ((pi * gen).sum() / gen.sum())                    # generation-weighted mean = 1
    out = pd.DataFrame({"hour": pi.index.astype(int), "pi": pi.values, "gen_mwh_mean": gen.values})
    per_day = h["pi_day"].unstack("day")
    per_day.columns = [f"pi_{c}" for c in per_day.columns]
    return out.join(per_day.reset_index(drop=True))


def charging_profiles() -> pd.DataFrame:
    hours = np.arange(24)
    night = np.isin(hours, [22, 23, 0, 1, 2, 3, 4, 5]).astype(float)
    noon = np.isin(hours, [10, 11, 12, 13, 14, 15]).astype(float)
    mid = np.isin(hours, [12, 13, 14, 15]).astype(float)
    prof = {
        "home_night": night / night.sum(),
        "workplace_solar_noon": noon / noon.sum(),
        "depot": 0.7 * night / night.sum() + 0.3 * mid / mid.sum(),
    }
    return pd.DataFrame([{"profile": p, "hour": int(h), "w": float(w[h])} for p, w in prof.items() for h in hours])


def profile_factor(pi: pd.DataFrame, w: pd.DataFrame, profile: str) -> float:
    """sum_h w_h pi_h: multiplier on the annual factor for a charging profile."""
    ww = w[w["profile"] == profile].set_index("hour")["w"]
    return float((pi.set_index("hour")["pi"] * ww).sum())


def main() -> int:
    ts = grid_india_psp.read_all()
    ef = fuel_factors(cea_baseline.read_stations())
    print(f"fuel factors FY 2025-26 (t/MWh): coal+lignite {ef['THERMAL']:.3f}, gas {ef['GAS']:.3f}")
    pi = pi_profile(ts, ef)
    w = charging_profiles()
    pi.to_parquet(cea_baseline.OUT / "tod_profile.parquet", index=False)
    w.to_parquet(cea_baseline.OUT / "charging_profile.parquet", index=False)
    with pd.option_context("display.width", 200, "display.float_format", "{:.3f}".format):
        print(pi.to_string(index=False))
    for p in w["profile"].unique():
        print(f"{p:22s} sum_h w_h pi_h = {profile_factor(pi, w, p):.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
