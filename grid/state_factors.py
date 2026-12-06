"""N1 India grid layer: annual state grid emission factors (Round 1 PDF Table 3, Eq. (1) EF_s,y).

Inputs (all CEA, see data/sources.csv):
  - CO2 Baseline Database v22: station net generation + CO2 by state, captive & import totals
  - Monthly Report of Renewable Generation, Mar 2026: state RE excl. large hydro
  - Power Supply Position - Energy, Mar 2026: state energy supplied (consumption)
  - All India Electricity Statistics (General Review 2025), Table 6.4: state T&D losses FY 2023-24

Method, for FY y and balancing area a (a state; J&K+Ladakh together; DVC on its own):

  G_a       = station net generation (thermal, hydro >25 MW, nuclear) + RE excl. large hydro
  CO2_a     = station CO2 (direct combustion CO2, as reported by CEA)
  EF_prod,a = CO2_a / G_a                                          (production-based; sensitivity)

  Consumption is put on the generation side with one national factor
      k = (sum_a G_a + G_extra) / sum_a E_a
  where G_extra = captive injection + net cross-border imports (CEA national totals) and E_a is
  energy supplied (PSP). k - 1 (~3%) is inter-state transmission loss not in the PSP figures.
  E'_a = k * E_a.

  Net-import pool: surplus areas export X_a = max(G_a - E'_a, 0); captive + imports also enter
  the pool.  EF_pool = (sum X_a EF_prod,a + CO2_extra) / (sum X_a + G_extra).
  Deficit areas import M_a = max(E'_a - G_a, 0) at EF_pool.

  EF_cons,a = (min(G_a, E'_a) EF_prod,a + M_a EF_pool) / E'_a      (consumption-based; DEFAULT)

  Conservation: sum_a E'_a EF_cons,a = total CO2, so the consumption-weighted mean equals the
  national weighted average rebuilt from the same data (CEA v22: 0.675 t/MWh for FY 2025-26).

State results: J&K and Ladakh share the area value. Jharkhand and West Bengal blend their own area
with DVC, which serves parts of both; the share of DVC load in Jharkhand is assumption A-N1-03
(default 0.5, unknown; to be ranked by N4). Andaman & Nicobar and Lakshadweep are stand-alone
diesel systems outside the CEA grid: no factor here.

Limitations (assumptions register):
  A-N1-01  CO2 only, direct combustion at the station (CEA scope); upstream fuel chain and CH4/N2O
           are added later in the LCI, not here.
  A-N1-02  Imports into a state are at the national pool mix, not the physical neighbour mix.
  A-N1-03  DVC load split between Jharkhand and West Bengal (default 50:50).
  A-N1-04  Captive injection and cross-border imports enter the national pool, not a state.
  A-N1-05  Factors are per kWh at the state periphery; distribution losses lambda_s,y are applied
           separately in Eq. (1) (column td_loss).
  A-N1-06  td_loss is CEA's T&D loss incl. unaccounted energy (see ingestion/etl/cea_general_review.py).
  A-N1-07  td_loss is FY 2023-24 (latest published), used with FY 2025-26 factors.

Run:  python -m grid.state_factors        -> data/processed/grid_state_fy2025.parquet
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ingestion.etl import cea_baseline, cea_general_review, cea_monthly

JKLA = "IN-JK+IN-LA"
STANDALONE = {"IN-AN", "IN-LD"}


@dataclass(frozen=True)
class GridResult:
    fy: str
    areas: pd.DataFrame        # per balancing area
    states: pd.DataFrame       # per ISO state code (published)
    ef_pool: float
    k_loss: float
    ef_national: float         # consumption-weighted mean of EF_cons (t/MWh)
    ef_cea_official: float


def _area_of(row) -> str:
    if "DVC" in row["system"]:
        return "DVC"
    if row["state_code"] in ("IN-JK", "IN-LA"):
        return JKLA
    return row["state_code"]


def build(fy: str = "2025-26", dvc_share_jharkhand: float = 0.5,
          stations: pd.DataFrame | None = None, national: pd.DataFrame | None = None,
          re_long: pd.DataFrame | None = None, psp: pd.DataFrame | None = None,
          td: pd.DataFrame | None = None, td_fy: str = "2023-24") -> GridResult:
    if not 0.0 <= dvc_share_jharkhand <= 1.0:
        raise ValueError("dvc_share_jharkhand must be in [0, 1]")
    stations = cea_baseline.read_stations() if stations is None else stations
    national = cea_baseline.read_national() if national is None else national
    re_long = cea_monthly.read_re_report() if re_long is None else re_long
    psp = cea_monthly.read_psp() if psp is None else psp
    td = cea_general_review.read_td_losses() if td is None else td
    td_loss = td[td["fy"] == td_fy].set_index("area")["td_loss"]

    # --- generation and CO2 by balancing area
    st = stations[stations["fy"] == fy].copy()
    st["area"] = st.apply(_area_of, axis=1)
    gen = st.groupby("area").agg(station_gwh=("net_gen_gwh", "sum"), co2_t=("co2_t", "sum"))
    re = cea_monthly.re_nonhydro(re_long, fy).drop(index="ALL", errors="ignore")
    re = re.rename(index={"IN-JK": JKLA, "IN-LA": JKLA}).groupby(level=0).sum()

    # --- consumption by balancing area (PSP); stand-alone islands excluded
    e = psp[(psp["fy"] == fy) & ~psp["area"].isin(STANDALONE | {"ALL"})].set_index("area")["supplied_mu"]

    areas = pd.DataFrame(index=sorted(set(gen.index) | set(re.index) | set(e.index)))
    areas = areas.drop(index=[a for a in areas.index if a in STANDALONE])
    areas["station_gwh"] = gen["station_gwh"].reindex(areas.index).fillna(0.0)
    areas["re_gwh"] = re.reindex(areas.index).fillna(0.0)
    areas["co2_t"] = gen["co2_t"].reindex(areas.index).fillna(0.0)
    areas["gen_gwh"] = areas["station_gwh"] + areas["re_gwh"]
    areas["supplied_gwh"] = e.reindex(areas.index).fillna(0.0)
    missing = areas.index[(areas["supplied_gwh"] == 0) & (areas["gen_gwh"] > 0)]
    if len(missing):
        raise ValueError(f"generation but no consumption data for {list(missing)}")

    n = national[national["fy"] == fy].iloc[0]
    g_extra = n.captive_injection_gwh + n.net_import_gwh
    co2_extra = n.extra_co2_t

    k = (areas["gen_gwh"].sum() + g_extra) / areas["supplied_gwh"].sum()
    areas["cons_gwh"] = k * areas["supplied_gwh"]
    with np.errstate(divide="ignore", invalid="ignore"):
        areas["ef_production"] = areas["co2_t"] / (areas["gen_gwh"] * 1000.0)   # t/MWh
    areas["export_gwh"] = (areas["gen_gwh"] - areas["cons_gwh"]).clip(lower=0.0)
    areas["import_gwh"] = (areas["cons_gwh"] - areas["gen_gwh"]).clip(lower=0.0)

    exp = areas["export_gwh"]
    ef_pool = ((exp * areas["ef_production"].fillna(0.0)).sum() * 1000.0 + co2_extra) / ((exp.sum() + g_extra) * 1000.0)
    own = np.minimum(areas["gen_gwh"], areas["cons_gwh"])
    areas["ef_consumption"] = (own * areas["ef_production"].fillna(0.0) + areas["import_gwh"] * ef_pool) / areas["cons_gwh"]

    ef_nat = (areas["cons_gwh"] * areas["ef_consumption"]).sum() / areas["cons_gwh"].sum()

    # --- publish per ISO state
    recs = []
    for a, r in areas.iterrows():
        if a in ("DVC", "OTHERS"):
            continue
        codes = ["IN-JK", "IN-LA"] if a == JKLA else [a]
        ef_c, ef_p, w = r.ef_consumption, r.ef_production, r.cons_gwh
        if a in ("IN-JH", "IN-WB"):
            share = dvc_share_jharkhand if a == "IN-JH" else 1.0 - dvc_share_jharkhand
            d = areas.loc["DVC"]
            dw = share * d.cons_gwh
            ef_c = (w * ef_c + dw * d.ef_consumption) / (w + dw)
            ef_p = (r.co2_t + share * d.co2_t) / ((r.gen_gwh + share * d.gen_gwh) * 1000.0)
        if a not in td_loss.index:
            raise ValueError(f"no T&D loss for {a} in FY {td_fy}")
        for c in codes:
            recs.append({"state_code": c, "fy": fy, "year": cea_baseline.fy_start(fy), "scenario": "historical",
                         "ef_production": float(ef_p), "ef_consumption": float(ef_c),
                         "td_loss": float(td_loss[a]), "td_loss_fy": td_fy,
                         "is_synthetic": False, "area": a})
    states = pd.DataFrame(recs).sort_values("state_code").reset_index(drop=True)
    return GridResult(fy, areas, states, float(ef_pool), float(k), float(ef_nat), float(n.ef_official))


def main() -> int:
    res = build()
    out = cea_baseline.OUT / "grid_state_fy2025.parquet"   # base year only; grid.scenarios publishes all years
    res.states.to_parquet(out, index=False)
    print(f"FY {res.fy}: k = {res.k_loss:.4f}, EF_pool = {res.ef_pool:.3f} t/MWh")
    print(f"consumption-weighted national = {res.ef_national:.4f} vs CEA official {res.ef_cea_official:.4f} "
          f"({abs(res.ef_national - res.ef_cea_official) / res.ef_cea_official:.2%})")
    cols = ["gen_gwh", "re_gwh", "cons_gwh", "export_gwh", "import_gwh", "ef_production", "ef_consumption"]
    with pd.option_context("display.width", 200, "display.float_format", "{:,.3f}".format):
        print(res.areas[cols].sort_values("cons_gwh", ascending=False).to_string())
    s = res.states.assign(ef_delivered=res.states.ef_consumption / (1 - res.states.td_loss))
    with pd.option_context("display.width", 200, "display.float_format", "{:,.3f}".format):
        print(s[["state_code", "ef_production", "ef_consumption", "td_loss", "ef_delivered"]].to_string(index=False))
    print(f"-> {out.relative_to(cea_baseline.ROOT)} ({len(res.states)} states)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
