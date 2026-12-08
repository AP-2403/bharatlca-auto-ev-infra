"""CS-C body materials (validation/cs_c_body.py): elasticities, taxonomy bands, the per-car arithmetic."""
import pytest

from validation import cs_c_body as cc


def test_greet_elasticities():
    assert cc.elasticity("ICEV") == pytest.approx(0.696, abs=0.002)
    assert cc.elasticity("HEV") == pytest.approx(0.678, abs=0.002)
    assert cc.elasticity("EV") == pytest.approx(0.679, abs=0.002)


def test_green_steel_taxonomy_bands():
    assert cc.band(0.65) == "5-star" and cc.band(1.6) == "4-star" and cc.band(2.1) == "3-star"
    assert cc.band(2.59).startswith("not green")


def test_evaluate_mass_production_and_use():
    mats = {"mild steel, BF-BOF": {"material": "mild steel", "ef": 3.6},
            "wrought aluminium, recycled": {"material": "wrought aluminium", "ef": 2.2},
            "wrought aluminium, primary": {"material": "wrought aluminium", "ef": 13.5}}
    car = {"powertrain": "petrol-E20", "biw_kg": 300.0, "kerb_kg": 1000.0}
    use = {"use_kg": 20000.0, "total_kg": 28000.0, "km": 150000.0}
    rows = {r["option"]: r for r in cc.evaluate(car, use, mats, draws=500)}
    base = rows["mild steel, BF-BOF"]
    assert base["net"] == 0 and base["mass"] == 300
    al = rows["wrought aluminium, recycled"]
    assert al["mass"] == pytest.approx(300 * 0.55)
    assert al["prod"] == pytest.approx(165 * 2.2 - 300 * 3.6)
    assert al["use"] == pytest.approx(20000 * cc.elasticity("ICEV") * (165 - 300) / 1000)
    assert al["p_lower"] == 1.0 and al["breakeven_km"] is None
    pr = rows["wrought aluminium, primary"]
    assert pr["prod"] > 0 and pr["breakeven_km"] == pytest.approx(pr["prod"] / (-pr["use"] / 150000))
    assert pr["net_p5"] < pr["net"] < pr["net_p95"]
