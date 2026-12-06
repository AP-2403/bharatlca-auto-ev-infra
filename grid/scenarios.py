"""N1 future grid: slow / planned / accelerated trajectories (Round 1 PDF §4.3:
"Future grids follow CEA/NEP trajectories as slow, planned and accelerated scenarios, reported side by side").

Anchors (national weighted average incl. RE, kg CO2/kWh net; same basis as CEA CO2 database):
  actual    FY 2017-18 .. 2025-26  CEA CO2 Baseline Database v22 ('Results' sheet)
  NEP       FY 2026-27 = 0.548, FY 2031-32 = 0.430   National Electricity Plan Vol-I (2023), Ch. 10 / summary
  OGM       FY 2029-30 = 0.477                       CEA Optimal Generation Capacity Mix 2029-30 v2.0
  (OGM lies on the straight line between the two NEP points, so both CEA plans agree.)

Observation: the actual FY 2025-26 value (0.675) is far above the NEP path (~0.57 for that year);
the grid runs about four years behind plan. Scenarios therefore start from the ACTUAL value:

  slow         continue the actual linear trend FY 2017-18 .. 2025-26
  planned      NEP rate of decline (slope between NEP 2026-27 and 2031-32) from the actual 2025-26 value
  accelerated  NEP 2031-32 level (0.430) reached on schedule, then the NEP slope continues

Assumptions register:
  A-N1-08  States follow the national trajectory multiplicatively: EF_s,y = EF_s,2025 * EF_IN,y / EF_IN,2025.
           Keeps the state ordering; zero-carbon hydro states stay at zero.
  A-N1-09  Beyond FY 2031-32 (NEP horizon) the scenario slopes are extrapolated linearly, floored at
           FLOOR kg/kWh; T&D losses are held at their latest value (conservative for BEVs).
  A-N1-10  Grid trajectories are scenarios, not sampled in Monte Carlo (PDF §4.4).

Run:  python -m grid.scenarios   -> data/processed/grid_state_year.parquet (historical + 3 scenarios)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from grid import state_factors
from ingestion.etl import cea_baseline

NEP_2026 = 0.548          # FY 2026-27
NEP_2031 = 0.430          # FY 2031-32
OGM_2029 = 0.477          # FY 2029-30 (consistency check only)
NEP_SLOPE = (NEP_2031 - NEP_2026) / (2031 - 2026)   # kg/kWh per year (negative)
FLOOR = 0.05
BASE_YEAR = 2025          # FY 2025-26
SCENARIOS = ("slow", "planned", "accelerated")


def historical_slope(national: pd.DataFrame, first: int = 2017, last: int = BASE_YEAR) -> float:
    """Least-squares slope of CEA's official national factor over FY first..last (kg/kWh per year)."""
    h = national[(national["year"] >= first) & (national["year"] <= last)]
    return float(np.polyfit(h["year"], h["ef_official"], 1)[0])


def national_trajectory(scenario: str, years, ef_base: float, slow_slope: float) -> pd.Series:
    years = np.asarray(list(years), dtype=int)
    t = years - BASE_YEAR
    if scenario == "slow":
        v = ef_base + slow_slope * t
    elif scenario == "planned":
        v = ef_base + NEP_SLOPE * t
    elif scenario == "accelerated":
        catch_up = (NEP_2031 - ef_base) / (2031 - BASE_YEAR)
        v = np.where(years <= 2031, ef_base + catch_up * t, NEP_2031 + NEP_SLOPE * (years - 2031))
    else:
        raise ValueError(f"unknown scenario {scenario!r}")
    v = np.where(years <= BASE_YEAR, ef_base, v)
    return pd.Series(np.maximum(v, FLOOR), index=years, name=scenario)


def build_table(years=range(BASE_YEAR, 2046), res: state_factors.GridResult | None = None,
                national: pd.DataFrame | None = None) -> pd.DataFrame:
    """grid_state_year table per contracts/templates/grid.schema.json (+ provenance columns)."""
    national = cea_baseline.read_national() if national is None else national
    res = state_factors.build() if res is None else res
    ef_base = float(national.loc[national["year"] == BASE_YEAR, "ef_official"].item())
    slow = historical_slope(national)

    hist = res.states.assign(scenario="historical")
    rows = [hist]
    for sc in SCENARIOS:
        traj = national_trajectory(sc, years, ef_base, slow)
        for y, v in traj.items():
            f = v / ef_base
            rows.append(res.states.assign(
                scenario=sc, year=int(y), fy=f"{y}-{(y + 1) % 100:02d}",
                ef_consumption=res.states["ef_consumption"] * f,
                ef_production=res.states["ef_production"] * f,
                national_ef=v))
    out = pd.concat(rows, ignore_index=True)
    out.loc[out["scenario"] == "historical", "national_ef"] = ef_base
    return out[["state_code", "fy", "year", "scenario", "ef_production", "ef_consumption", "td_loss",
                "td_loss_fy", "national_ef", "is_synthetic", "area"]]


def main() -> int:
    nat = cea_baseline.read_national()
    ef_base = float(nat.loc[nat["year"] == BASE_YEAR, "ef_official"].item())
    slow = historical_slope(nat)
    print(f"base FY 2025-26 = {ef_base:.3f}; actual trend {slow:+.4f}/yr; NEP slope {NEP_SLOPE:+.4f}/yr")
    print(f"NEP path implies {NEP_2026 - NEP_SLOPE:.3f} for FY 2025-26 vs actual {ef_base:.3f} "
          f"(OGM 2029-30 {OGM_2029} vs NEP line {NEP_2026 + 3 * NEP_SLOPE:.3f})")
    yrs = [2025, 2026, 2028, 2030, 2031, 2035, 2040, 2045]
    print(pd.DataFrame({sc: national_trajectory(sc, yrs, ef_base, slow) for sc in SCENARIOS}).round(3).to_string())
    t = build_table(national=nat)
    out = cea_baseline.OUT / "grid_state_year.parquet"
    t.to_parquet(out, index=False)
    print(f"-> {out.relative_to(cea_baseline.ROOT)}: {len(t)} rows, {t['state_code'].nunique()} states, "
          f"years {t['year'].min()}-{t['year'].max()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
