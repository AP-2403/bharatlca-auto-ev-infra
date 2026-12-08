"""N2 fuel pathways: CNG from domestic gas / LNG / CBG, with methane slip.
(Round 1 PDF Table 3: "CNG from domestic gas / LNG / CBG with methane slip".)

    CI_CNG = s_dom WTT_dom + s_lng WTT_lng + s_cbg WTT_cbg + (1 - s_cbg) TTW_fossil + SLIP
    SLIP   = slip * (1 / LHV_CH4) * GWP100_CH4      g CO2e / MJ

Shares: domestic vs LNG from PPAC Ready Reckoner Table 3.4 (net production vs LNG import, FY);
CBG share is a scenario input until SATAT data is loaded (default 0).
WTT / TTW from ICCT (2021) Table A.19, which already include upstream production leakage.

A-N2-05  'slip' is the EXTRA methane lost downstream of the city-gate (compression, dispensing,
         vehicle crankcase / unburnt tailpipe CH4), as a fraction of gas delivered. Default 0.5%,
         range 0-2%: no Indian measurement found -> flagged for the N4 gap list.
A-N2-06  CBG combustion CO2 is biogenic (TTW 0); sewage-biomethane WTT used as proxy.
A-N2-14  Slip from the CBG share is biogenic methane (IPCC AR6 non-fossil CH4, GWP100 27.0); slip from the fossil
         share keeps 29.8. Reported in the biogenic part of the GHG split (PDF §4.1).
"""
from __future__ import annotations

from fuels.e20 import _val, pathways

LHV_CH4_MJ_PER_KG = 50.0
GWP100_CH4_FOSSIL = 29.8         # IPCC AR6, as in db/seed/cf_ipcc_ar6_gwp100.csv
GWP100_CH4_BIO = 27.0            # IPCC AR6 non-fossil CH4 (A-N2-14)
DEFAULT_SLIP = 0.005


def slip_g_per_mj(slip: float, cbg_share: float = 0.0) -> float:
    if not 0.0 <= slip < 0.2:
        raise ValueError("slip must be a fraction in [0, 0.2)")
    return slip * 1000.0 / LHV_CH4_MJ_PER_KG * ((1 - cbg_share) * GWP100_CH4_FOSSIL + cbg_share * GWP100_CH4_BIO)


def biogenic_slip_g_per_mj(cbg_share: float, slip: float = DEFAULT_SLIP) -> float:
    """The biogenic-methane part of the slip term (A-N2-14)."""
    return slip * 1000.0 / LHV_CH4_MJ_PER_KG * cbg_share * GWP100_CH4_BIO


def cng_ci(lng_share: float, cbg_share: float = 0.0, slip: float = DEFAULT_SLIP, df=None) -> float:
    if not (0.0 <= lng_share <= 1.0 and 0.0 <= cbg_share <= 1.0):
        raise ValueError("shares must be in [0, 1]")
    df = pathways() if df is None else df
    fossil = 1.0 - cbg_share
    wtt = (fossil * ((1 - lng_share) * _val(df, "cng_domestic", "wtt") + lng_share * _val(df, "cng_lng", "wtt"))
           + cbg_share * _val(df, "cng_cbg", "wtt"))
    return wtt + fossil * _val(df, "cng_fossil", "ttw") + slip_g_per_mj(slip, cbg_share)


def main() -> int:
    from ingestion.etl import ppac
    g = ppac.read_gas_balance().set_index("fy")
    lng = float(g.loc["2025-26", "lng_share"])
    print(f"LNG share FY 2025-26 = {lng:.3f}")
    for slip in (0.0, DEFAULT_SLIP, 0.02):
        print(f"  slip {slip:.1%}: CNG {cng_ci(lng, 0.0, slip):.1f} g CO2e/MJ")
    print(f"  CBG 10%, slip 0.5%: {cng_ci(lng, 0.10):.1f} g CO2e/MJ")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
