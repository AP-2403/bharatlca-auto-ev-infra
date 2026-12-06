"""N2 fuel pathways: petrol-ethanol blends by feedstock, with a land-use-change (LUC) toggle.
(Round 1 PDF Table 3: "E20 by feedstock (maize, FCI rice, cane juice, molasses) + LUC toggle".)

Well-to-wheel carbon intensity per MJ of blend, energy-weighted:

    x_E   = v LHV_E / (v LHV_E + (1-v) LHV_P)                    ethanol energy share
    CI_E  = sum_f m_f (WTT_f + luc * ILUC_f)                       ethanol mix (biogenic TTW = 0)
    CI_b  = (1 - x_E) (WTT_P + TTW_P) + x_E CI_E                   g CO2e / MJ blend

v = blend by volume (PPAC Table 6.10), m_f = feedstock share of ethanol (PPAC Table 6.10 A, ESY),
LHV per volume from RED II Annex III: ethanol 21 MJ/L, petrol 32 MJ/L.
Pathway values: fuels/pathways.csv (every row: source, table, pedigree).

Assumptions register:
  A-N2-01  Indian grain distilleries are coal-fired. Grain WTT rows are the GREET dry-mill pathway re-run
           with Indian energy (ingestion/etl/greet_ethanol.py, A-N2-10..13): coal boiler central, residue
           boiler low; RED II 'lignite CHP' (maize 56.3, other cereals 59.5) is kept as the cross-check.
  A-N2-02  Damaged food grain is a residue: ILUC 0 (sensitivity: cereals value).
  A-N2-03  B-heavy molasses uses the molasses value (ICCT), though it diverts part of the sugar.
  A-N2-04  Feedstock shares by volume of ethanol received are used as energy shares (same fuel).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from integration.pedigree import Pedigree, gsd

CSV = Path(__file__).with_name("pathways.csv")
LHV_ETHANOL_MJ_L = 21.0       # RED II Annex III
LHV_PETROL_MJ_L = 32.0
ETHANOL_FEEDSTOCKS = ("maize", "fci_rice", "damaged_grain", "cane_juice", "b_heavy_molasses", "c_heavy_molasses")


def pathways() -> pd.DataFrame:
    df = pd.read_csv(CSV)
    df["gsd"] = [gsd(Pedigree(int(r.rel), int(r.comp), int(r.temp), int(r.geo), int(r.tech))) for r in df.itertuples()]
    df["dqi"] = df[["rel", "comp", "temp", "geo", "tech"]].mean(axis=1)
    return df


def _val(df: pd.DataFrame, pathway: str, component: str, col: str = "value_g_per_mj") -> float:
    r = df[(df["pathway"] == pathway) & (df["component"] == component)]
    if len(r) != 1:
        raise KeyError(f"{pathway}/{component}")
    v = r[col].item()
    return float(r["value_g_per_mj"].item() if pd.isna(v) else v)


def energy_share(v_ethanol: float) -> float:
    if not 0.0 <= v_ethanol <= 1.0:
        raise ValueError("blend must be a volume fraction in [0, 1]")
    e = v_ethanol * LHV_ETHANOL_MJ_L
    return e / (e + (1.0 - v_ethanol) * LHV_PETROL_MJ_L)


@dataclass(frozen=True)
class BlendResult:
    blend_vol: float
    ethanol_energy_share: float
    ci_ethanol: float          # g CO2e / MJ ethanol
    ci_petrol: float
    ci_blend: float            # g CO2e / MJ blend
    per_feedstock: dict[str, float]


def ethanol_ci(mix: dict[str, float], luc: bool = True, bound: str = "value_g_per_mj",
               df: pd.DataFrame | None = None) -> tuple[float, dict[str, float]]:
    df = pathways() if df is None else df
    unknown = set(mix) - set(ETHANOL_FEEDSTOCKS)
    if unknown:
        raise KeyError(f"unknown feedstocks {unknown}")
    tot = sum(mix.values())
    if abs(tot - 1.0) > 0.01:
        raise ValueError(f"feedstock shares sum to {tot:.3f}, expected 1")
    per = {f: _val(df, f, "wtt", bound) + (_val(df, f, "iluc", bound) if luc else 0.0) for f in mix}
    return sum(mix[f] / tot * per[f] for f in mix), per


def blend(v_ethanol: float, mix: dict[str, float], luc: bool = True, bound: str = "value_g_per_mj",
          df: pd.DataFrame | None = None) -> BlendResult:
    df = pathways() if df is None else df
    x = energy_share(v_ethanol)
    ci_e, per = ethanol_ci(mix, luc, bound, df)
    ci_p = _val(df, "petrol", "wtt") + _val(df, "petrol", "ttw")
    return BlendResult(v_ethanol, x, ci_e, ci_p, (1 - x) * ci_p + x * ci_e, per)


def ppac_mix(esy: str = "2024-25") -> dict[str, float]:
    from ingestion.etl import ppac
    fs = ppac.read_feedstock_shares()
    s = fs[fs["esy"] == esy].set_index("feedstock")["share"]
    return (s / s.sum()).to_dict()


def main() -> int:
    from ingestion.etl import ppac
    mix = ppac_mix("2024-25")
    v = ppac.read_blend()["2024-25"]
    for luc in (False, True):
        r = blend(0.20, mix, luc)
        print(f"E20 LUC={'on ' if luc else 'off'}: ethanol {r.ci_ethanol:.1f} g/MJ, blend {r.ci_blend:.1f} g/MJ "
              f"vs petrol {r.ci_petrol:.0f} ({r.ci_blend / r.ci_petrol - 1:+.1%}); x_E = {r.ethanol_energy_share:.3f}")
    print(f"actual ESY 2024-25 blend {v:.2%}: {blend(v, mix).ci_blend:.1f} g/MJ (LUC on)")
    for f, ci in blend(0.20, mix).per_feedstock.items():
        print(f"  {f:18s} {ci:5.1f} g/MJ ethanol   share {mix[f]:.1%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
