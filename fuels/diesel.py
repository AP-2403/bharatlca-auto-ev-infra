"""N2 fuel pathways: diesel (Round 1 PDF Table 4, Energy "Full": "petrol-E20, diesel, CNG").

    CI_diesel = WTT_fossil diesel + TTW_fossil diesel        g CO2e / MJ

WTT and TTW from ICCT (2021) Table A.18, India diesel mix (the same table family as petrol, A.17, and natural gas,
A.19). Energy content per litre from RED II Annex III, as petrol in fuels/e20.py.

Assumptions register:
  A-N2-15  Indian diesel is taken as B0 (no biodiesel): ICCT Table A.18 gives a 0 % biodiesel share for 2020 and
           only 3.8 % (used cooking oil, MSW) by 2030 under its own scenario; no blending mandate is in force for
           retail diesel. All diesel GHG is fossil in the GHG split. Upstream follows ICCT's EU/US-based diesel
           value, with the same pedigree as petrol (geographic 4).
  A-N2-16  Diesel LHV 36 MJ/L (RED II Annex III).
"""
from __future__ import annotations

import pandas as pd

from fuels.e20 import _val, pathways

LHV_DIESEL_MJ_L = 36.0          # A-N2-16


def diesel_ci(df: pd.DataFrame | None = None) -> float:
    """g CO2e / MJ, well to wheel."""
    df = pathways() if df is None else df
    return _val(df, "diesel", "wtt") + _val(df, "diesel", "ttw")
