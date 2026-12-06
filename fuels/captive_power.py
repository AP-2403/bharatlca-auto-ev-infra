"""N2: captive coal power in metals (Round 1 PDF Table 3: "captive coal in metals").

Electricity used by an Indian aluminium smelter or steel plant is mostly NOT grid power. CEA
General Review 2025 Table 5.5 (FY 2023-24) gives, by industry, captive generation by mode, the
part self-consumed and the part imported from utilities.

  EF_cap,i   = sum_m g_m,i EF_m / sum_m g_m,i              captive mix (gross generation shares)
  s_i        = self-consumed captive / total consumed       captive share of the industry's electricity
  EF_elec,i  = s_i EF_cap,i + (1 - s_i) EF_grid             t CO2 / MWh used in the industry

EF_m (t CO2/MWh net, CEA CO2 Baseline Database v22, same FY 2023-24):
  steam   = coal + lignite fleet average          A-N2-07
  gas     = gas fleet average
  diesel  = 74.1 t CO2/TJ (IPCC 2006) / 35 %      A-N2-09
  hydro, solar, wind, biomass = 0 (biomass CO2 biogenic)
EF_grid default = national weighted average (CEA), industry at HV so no distribution loss applied.

Assumptions register:
  A-N2-07  Captive steam plants emit at the utility coal+lignite fleet average per net MWh. Captive
           units are smaller and usually less efficient -> likely an UNDERESTIMATE; N4 gap.
  A-N2-08  Steel 'steam' includes waste-heat and blast-furnace / coke-oven gas plants whose fuel is
           already counted in the iron-making process; treating it all as coal double-counts part of
           it -> OVERESTIMATE for steel. Share unknown -> N4 gap; sensitivity: steel_by_product_share.
  A-N2-09  Captive diesel at 35 % efficiency.
"""
from __future__ import annotations

import pandas as pd

from ingestion.etl import cea_baseline, cea_general_review

EF_DIESEL = 74.1 * 3.6 / 1000 / 0.35          # t CO2 / MWh
METALS = ("Aluminium", "Iron & Steel", "Non Ferrous")


def mode_factors(stations: pd.DataFrame, fy: str = "2023-24") -> dict[str, float]:
    s = stations[(stations["fy"] == fy) & (stations["type"] == "THERMAL")]
    g = s.groupby("fuel")[["net_gen_gwh", "co2_t"]].sum()
    coal = g.loc[g.index.isin(["COAL", "LIGN"])].sum()
    return {"steam": coal.co2_t / coal.net_gen_gwh / 1000, "gas": g.loc["GAS", "co2_t"] / g.loc["GAS", "net_gen_gwh"] / 1000,
            "diesel": EF_DIESEL, "hydro": 0.0, "solar": 0.0, "wind": 0.0, "biomass": 0.0}


def industry_factors(captive: pd.DataFrame, ef_mode: dict[str, float], ef_grid: float,
                     steel_by_product_share: float = 0.0) -> pd.DataFrame:
    if not 0.0 <= steel_by_product_share <= 1.0:
        raise ValueError("steel_by_product_share must be in [0, 1]")
    modes = cea_general_review.CAPTIVE_MODES
    out = []
    for ind, r in captive.iterrows():
        g = r[modes].astype(float)
        co2 = sum(g[m] * ef_mode[m] for m in modes)
        if ind == "Iron & Steel":
            co2 -= steel_by_product_share * g["steam"] * ef_mode["steam"]
        ef_cap = co2 / g.sum()
        s = r["self_gwh"] / r["consumed_gwh"]
        out.append({"industry": ind, "fy": r["fy"], "steam_share": g["steam"] / g.sum(), "captive_share": s,
                    "ef_captive": ef_cap, "ef_grid": ef_grid, "ef_electricity": s * ef_cap + (1 - s) * ef_grid})
    return pd.DataFrame(out).set_index("industry")


def build(fy: str = "2023-24", ef_grid: float | None = None, steel_by_product_share: float = 0.0) -> pd.DataFrame:
    cap = cea_general_review.read_captive()
    ef = mode_factors(cea_baseline.read_stations(), fy)
    if ef_grid is None:
        n = cea_baseline.read_national()
        ef_grid = float(n.loc[n["fy"] == fy, "ef_official"].item())
    return industry_factors(cap.loc[list(METALS)], ef, ef_grid, steel_by_product_share)


def main() -> int:
    t = build()
    with pd.option_context("display.width", 200, "display.float_format", "{:.3f}".format):
        print(t.to_string())
    print("steel with 30% by-product steam:", f"{build(steel_by_product_share=0.3).loc['Iron & Steel', 'ef_electricity']:.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
