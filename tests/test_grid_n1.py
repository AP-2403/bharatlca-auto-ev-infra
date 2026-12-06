"""N1 grid layer: CEA monthly report parsers and state factor model.

Needs the raw CEA files in data/raw/cea/ (git-ignored, versioned with DVC); skipped otherwise.
"""
import pytest

from ingestion.etl import cea_baseline, cea_general_review, cea_monthly

HAVE_DATA = all(p.exists() for p in (cea_baseline.RAW, cea_monthly.RE_PDF, cea_monthly.PSP_PDF, cea_general_review.PDF))
pytestmark = pytest.mark.skipif(not HAVE_DATA, reason="CEA raw files not in data/raw/cea/")


@pytest.fixture(scope="module")
def inputs():
    return {"stations": cea_baseline.read_stations(), "national": cea_baseline.read_national(),
            "re_long": cea_monthly.read_re_report(), "psp": cea_monthly.read_psp(),
            "td": cea_general_review.read_td_losses()}


@pytest.fixture(scope="module")
def res(inputs):
    from grid.state_factors import build
    return build("2025-26", **inputs)


def test_registered_files():
    assert cea_baseline.sha256(cea_monthly.RE_PDF) == cea_monthly.RE_SHA256
    assert cea_baseline.sha256(cea_monthly.PSP_PDF) == cea_monthly.PSP_SHA256
    assert cea_baseline.sha256(cea_general_review.PDF) == cea_general_review.SHA256


def test_re_excluding_large_hydro_matches_cea_national(inputs):
    # CEA CO2 database 'Net Renewable Generation' FY 2025-26 = 310,580 GWh
    nh = cea_monthly.re_nonhydro(inputs["re_long"], "2025-26")
    assert nh["ALL"] == pytest.approx(310_580, rel=1e-3)


def test_psp_all_india(inputs):
    psp = inputs["psp"]
    assert psp.loc[psp["area"] == "ALL", "supplied_mu"].item() == pytest.approx(1_706_985)
    assert psp.loc[psp["area"] == "IN-MH", "supplied_mu"].item() == pytest.approx(202_854)


def test_national_within_1pct_of_cea(res):
    # PDF §6.1 Week 2 exit test
    assert abs(res.ef_national - res.ef_cea_official) / res.ef_cea_official <= 0.01


def test_co2_and_energy_are_conserved(res, inputs):
    a = res.areas
    n = inputs["national"].set_index("fy").loc["2025-26"]
    total_co2_t = a["co2_t"].sum() + n.extra_co2_t
    assert (a["cons_gwh"] * a["ef_consumption"]).sum() * 1000 == pytest.approx(total_co2_t, rel=1e-9)
    assert a["export_gwh"].sum() + n.captive_injection_gwh + n.net_import_gwh == pytest.approx(a["import_gwh"].sum())


def test_every_grid_state_has_a_plausible_factor(res):
    s = res.states.set_index("state_code")
    assert len(s) == 34                                      # 36 states/UTs minus A&N and Lakshadweep islands
    assert "IN-AN" not in s.index and "IN-LD" not in s.index
    assert s["ef_consumption"].between(0.0, 1.2).all()
    assert s["ef_production"].between(0.0, 1.2).all()
    assert s.loc["IN-JK", "ef_consumption"] == s.loc["IN-LA", "ef_consumption"]


def test_known_physical_ordering(res):
    s = res.states.set_index("state_code")["ef_consumption"]
    for clean in ("IN-KA", "IN-RJ", "IN-GJ", "IN-HP"):       # high RE / hydro share
        assert s[clean] < res.ef_national
    for coal in ("IN-CT", "IN-BR", "IN-JH"):                 # coal-dominated
        assert s[coal] > res.ef_national
    # Delhi imports ~90% of its supply: consumption factor far above its gas-based production factor
    d = res.states.set_index("state_code").loc["IN-DL"]
    assert d.ef_consumption > 1.5 * d.ef_production


def test_dvc_split_assumption_only_moves_jh_and_wb(inputs):
    from grid.state_factors import build
    lo = build("2025-26", dvc_share_jharkhand=0.3, **inputs).states.set_index("state_code")["ef_consumption"]
    hi = build("2025-26", dvc_share_jharkhand=0.7, **inputs).states.set_index("state_code")["ef_consumption"]
    changed = set(lo.index[(lo - hi).abs() > 1e-12])
    assert changed <= {"IN-JH", "IN-WB"}


def test_td_losses(inputs, res):
    td = inputs["td"].set_index(["area", "fy"])["td_loss"]
    assert td[("ALL", "2023-24")] == pytest.approx(0.1763)
    assert td[("IN-MH", "2023-24")] == pytest.approx(0.1538)
    s = res.states.set_index("state_code")
    assert s["td_loss"].between(0.05, 0.6).all()
    assert s.loc["IN-JK", "td_loss"] == s.loc["IN-LA", "td_loss"] == pytest.approx(0.4808)
