"""N2 fuel pathways: E20 by feedstock with LUC toggle; CNG mix with methane slip."""
import pytest

from fuels import cng, e20


def test_energy_share_of_e20():
    # 0.2*21 / (0.2*21 + 0.8*32)
    assert e20.energy_share(0.20) == pytest.approx(4.2 / 29.8)
    assert e20.energy_share(0.0) == 0.0 and e20.energy_share(1.0) == 1.0


def test_every_pathway_row_is_cited_and_scored():
    df = e20.pathways()
    assert df["source_id"].notna().all() and df["locator"].notna().all()
    assert df[["rel", "comp", "temp", "geo", "tech"]].isin([1, 2, 3, 4, 5]).all().all()
    assert (df["gsd"] >= 1.0).all()
    for f in e20.ETHANOL_FEEDSTOCKS:
        assert {"wtt", "iluc"} <= set(df.loc[df["pathway"] == f, "component"])


def test_single_feedstock_hand_calc():
    r = e20.blend(0.20, {"maize": 1.0}, luc=True)
    x = 4.2 / 29.8
    wtt = e20.pathways().set_index(["pathway", "component"]).loc[("maize", "wtt"), "value_g_per_mj"]
    assert r.ci_ethanol == pytest.approx(wtt + 12)                      # re-run WTT + RED II Annex VIII ILUC
    assert r.ci_blend == pytest.approx((1 - x) * 93 + x * (wtt + 12))
    assert e20.blend(0.20, {"maize": 1.0}, luc=False).ci_ethanol == pytest.approx(wtt)


def test_luc_toggle_and_bounds_ordering():
    mix = {"maize": 0.5, "fci_rice": 0.2, "cane_juice": 0.2, "b_heavy_molasses": 0.1}
    off, on = e20.blend(0.2, mix, luc=False), e20.blend(0.2, mix, luc=True)
    assert off.ci_blend < on.ci_blend < on.ci_petrol
    lo = e20.blend(0.2, mix, bound="low").ci_ethanol
    hi = e20.blend(0.2, mix, bound="high").ci_ethanol
    assert lo < on.ci_ethanol < hi


def test_bad_inputs():
    with pytest.raises(ValueError):
        e20.blend(0.2, {"maize": 0.5})
    with pytest.raises(KeyError):
        e20.blend(0.2, {"wheat": 1.0})
    with pytest.raises(ValueError):
        e20.energy_share(1.2)


def test_cng_matches_icct_india_mix():
    # ICCT 2021 Table A.19: 50:50 domestic/LNG India mix = 79 g CO2e/MJ (2020)
    assert cng.cng_ci(0.5, 0.0, slip=0.0) == pytest.approx(78.5)
    assert cng.slip_g_per_mj(0.01) == pytest.approx(0.01 * 20 * 29.8)
    assert cng.cng_ci(0.5, 0.1) < cng.cng_ci(0.5, 0.0)
    assert cng.cng_ci(1.0, 0.0, 0.0) > cng.cng_ci(0.0, 0.0, 0.0)


def test_every_pathway_row_cites_a_registered_source():
    import csv
    from pathlib import Path
    with open(Path(__file__).resolve().parents[1] / "data" / "sources.csv", encoding="utf-8", newline="") as f:
        registered = {r["id"] for r in csv.DictReader(f)}
    assert set(e20.pathways()["source_id"]) <= registered
