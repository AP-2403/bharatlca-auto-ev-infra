"""Grain ethanol re-run with Indian energy (Round 1 PDF §5 level 4) -> fuels/pathways.csv."""
import pandas as pd
import pytest

from ingestion.etl import greet
from ingestion.etl import greet_ethanol as ge

pytestmark = pytest.mark.skipif(not (greet.G1.exists() and ge.CEA_GUIDE.exists()), reason="GREET / CEA guide absent")


@pytest.fixture(scope="module")
def res():
    return ge.rerun()


def test_inputs_read_from_greet_and_cea():
    assert ge.indian_coal_co2() == pytest.approx(95.8 * 0.98 * ge.MJ_PER_MMBTU)      # CEA v22 App. B
    f = ge.fuel_factors()
    assert f["coal_in"] > f["ng_us"] > f["biomass"] > 0
    d = ge.dry_mill()
    assert d["lhv_btu_gal"] == 76330
    assert 0.25 < d["q_ng"] < 0.35 and 5 < d["e_conv_kwh"] < 12                         # per mmBtu ethanol


def test_rerun_identity_and_triangulation(res):
    d, f = ge.dry_mill(), ge.fuel_factors()
    us = (d["feed"] + d["fuel"]) / ge.MJ_PER_MMBTU
    delta = (d["q_ng"] * (f["coal_in"] - f["ng_us"])
             + (d["e_conv_kwh"] + d["e_farm_kwh"]) * (res["x_el_in"] - res["x_el_us"])) / ge.MJ_PER_MMBTU
    assert res["maize_coal"] == pytest.approx(us + delta)
    assert res["maize_biomass"] < res["greet_us"] < res["maize_coal"] < res["maize_high"]
    assert abs(res["maize_coal"] / ge.RED_LIGNITE_CHP["maize"] - 1) < 0.15                # RED II lignite CHP
    assert res["cereals_coal"] / res["maize_coal"] == pytest.approx(59.5 / 56.3)


def test_pathways_csv_carries_the_rerun(res):
    df = pd.read_csv(ge.PATHWAYS).set_index(["pathway", "component"])
    for p, k in (("maize", "maize"), ("fci_rice", "cereals"), ("damaged_grain", "cereals")):
        row = df.loc[(p, "wtt")]
        assert row["value_g_per_mj"] == pytest.approx(round(res[f"{k}_coal"], 1))
        assert row["low"] < row["value_g_per_mj"] < row["high"]
        assert row["source_id"] == greet.SOURCE_ID
