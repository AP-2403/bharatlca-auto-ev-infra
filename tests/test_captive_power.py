"""N2 captive power in metals: CEA General Review Table 5.5 parser and industry factors."""
import pandas as pd
import pytest

from fuels import captive_power as cp
from ingestion.etl import cea_baseline, cea_general_review

EF = {"steam": 1.0, "gas": 0.5, "diesel": 0.75, "hydro": 0.0, "solar": 0.0, "wind": 0.0, "biomass": 0.0}


def toy():
    r = {m: 0.0 for m in cea_general_review.CAPTIVE_MODES} | {"steam": 90.0, "solar": 10.0,
                                                             "self_gwh": 80.0, "consumed_gwh": 100.0, "fy": "x"}
    return pd.DataFrame([r | {"industry": "Aluminium"}, r | {"industry": "Iron & Steel"}]).set_index("industry")


def test_hand_calc():
    t = cp.industry_factors(toy(), EF, ef_grid=0.7)
    a = t.loc["Aluminium"]
    assert a.ef_captive == pytest.approx(0.9)
    assert a.captive_share == pytest.approx(0.8)
    assert a.ef_electricity == pytest.approx(0.8 * 0.9 + 0.2 * 0.7)


def test_steel_by_product_lowers_only_steel():
    t0 = cp.industry_factors(toy(), EF, 0.7)
    t3 = cp.industry_factors(toy(), EF, 0.7, steel_by_product_share=0.3)
    assert t3.loc["Aluminium"].ef_electricity == t0.loc["Aluminium"].ef_electricity
    assert t3.loc["Iron & Steel"].ef_captive == pytest.approx((90 * 0.7) / 100)
    with pytest.raises(ValueError):
        cp.industry_factors(toy(), EF, 0.7, steel_by_product_share=1.5)


HAVE = cea_general_review.PDF.exists() and cea_baseline.RAW.exists()


@pytest.mark.skipif(not HAVE, reason="CEA raw files absent")
def test_real_captive_table():
    c = cea_general_review.read_captive()
    assert c.loc["Aluminium", "gross_gwh"] == pytest.approx(51782.81)
    assert c.loc["Iron & Steel", "consumed_gwh"] == pytest.approx(83202.90)
    # captive export to utilities = CEA CO2 database 'captive injection' FY 2023-24 (16,400 GWh)
    n = cea_baseline.read_national().set_index("fy")
    assert c.loc["Total", "export_gwh"] == pytest.approx(n.loc["2023-24", "captive_injection_gwh"], rel=1e-3)
    t = cp.build()
    assert t.loc["Aluminium", "captive_share"] == pytest.approx(46098.77 / 52316.70)
    assert t.loc["Aluminium", "ef_electricity"] > t.loc["Aluminium", "ef_grid"]
    assert 0.9 < t.loc["Aluminium", "ef_captive"] < 1.05
