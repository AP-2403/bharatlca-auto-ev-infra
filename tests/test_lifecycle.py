"""CS-A life cycle (engine/lifecycle.py, validation/cs_a_lifecycle.py): use phase, maintenance, ICCT benchmark."""
import numpy as np
import pytest

from engine.lifecycle import LIFETIME_KM, UseInputs, annual_use, maintenance_demand
from engine.usephase import FuelPathway
from ingestion.etl import greet, greet_car
from validation import cs_a_lifecycle as cs

pytestmark = pytest.mark.skipif(not (greet.G1.exists() and greet.G2.exists()), reason="GREET workbooks absent")


@pytest.fixture(scope="module")
def rows():
    return cs.run()


def _get(rows, vid, st="IN-MH", y=2026, sc="planned"):
    return next(r for r in rows if (r["id"], r["state"], r["year"], r["scenario"]) == (vid, st, y, sc))


def test_greet_replacements():
    r = greet_car.replacements("ICEV")
    assert r["lifetime_km"] == pytest.approx(173_151 * 1.609344)
    assert (r["tyre_sets"], r["lead_acid"], r["li_ion"]) == (3, 2, 0)
    assert r["fluids"]["engine-oil"] == 39 and r["fluids"]["adhesives"] == 0


def test_use_phase_equations_by_hand():
    d = LIFETIME_KM / 15
    bev = {"powertrain": "BEV", "lab_energy": 0.1, "lab_energy_unit": "kWh/km"}
    u = UseInputs(rho=1.2, ef_sy=np.full(15, 0.7), lambda_sy=np.full(15, 0.2), w_h=np.full(24, 1 / 24),
                  pi_h=np.ones(24), grid_lc=1.05)
    assert annual_use(bev, u) == pytest.approx(np.full(15, d * 0.1 * 1.2 * 0.7 * 1.05 / 0.8))
    ice = {"powertrain": "petrol-E20", "lab_energy": 0.04, "lab_energy_unit": "L/km"}
    u = UseInputs(rho=1.24, mj_per_l_or_kg=29.8, fuel=FuelPathway(0.093, 0.062, 0.141))
    per_mj = 0.859 * 0.093 + 0.141 * 0.062
    assert annual_use(ice, u).sum() == pytest.approx(LIFETIME_KM * 0.04 * 29.8 * 1.24 * per_mj)


def test_maintenance_scales_greet_replacements():
    repl = greet_car.replacements("ICEV")
    bom = [{"component": "tyres", "material_flow_id": "rubber", "mass_kg": 20.0},
           {"component": "other", "material_flow_id": "battery-lead-acid", "mass_kg": 10.0},
           {"component": "fluids", "material_flow_id": "engine-oil", "mass_kg": 4.0},
           {"component": "body", "material_flow_id": "steel", "mass_kg": 500.0}]
    prod = {"rubber": "r", "battery-lead-acid": "b", "engine-oil": "o", "steel": "s"}
    k = LIFETIME_KM / repl["lifetime_km"]
    assert maintenance_demand(bom, repl, LIFETIME_KM, prod) == pytest.approx({"r": 60 * k, "b": 20 * k, "o": 156 * k})


def test_grid_drives_bev_only(rows):
    bev = {(r["state"], r["year"], r["scenario"]): r["g_per_km"] for r in rows if r["powertrain"] == "BEV"}
    for y in cs.PURCHASE_YEARS:
        for sc in cs.SCENARIOS:
            assert bev[("IN-KA", y, sc)] < bev[("IN-MH", y, sc)] < bev[("IN-UP", y, sc)]
        for st in cs.STATES:
            assert bev[(st, y, "accelerated")] < bev[(st, y, "planned")] < bev[(st, y, "slow")]
    for st in cs.STATES:
        assert bev[(st, 2030, "planned")] < bev[(st, 2026, "planned")]
    petrol = {r["g_per_km"] for r in rows if r["powertrain"] == "petrol-E20"}
    assert max(petrol) == pytest.approx(min(petrol))                     # fuels are not state- or year-specific


def test_stages_add_up_and_curve_ends_at_total(rows):
    for r in rows:
        assert sum(r["stages"].values()) == pytest.approx(r["total"])
        assert r["cumulative"][0] == pytest.approx(r["stages"]["production"] + r["stages"]["distribution"])
        assert r["cumulative"][-1] == pytest.approx(r["total"])
        assert r["km"][-1] == pytest.approx(LIFETIME_KM)


def test_icct_benchmark(rows):
    """PDF §4.5 item 2: within the ICCT review's Indian ranges (+/-15 %), Table 5 (sedans) and Table 6."""
    for vid in {r["id"] for r in rows}:
        r = _get(rows, vid)
        lo, hi, _ = cs.ICCT_SEDAN[cs.PT_CLASS[r["powertrain"]]]
        assert lo * 0.85 <= r["g_per_km"] <= hi * 1.15, vid
    rel = _get(rows, "compact-tigor-bev")["total"] / _get(rows, "compact-dzire-petrol")["total"] - 1
    lo, hi = cs.ICCT_BEV_VS_ICE["sedan"]
    assert lo - 0.15 <= rel <= hi + 0.15
    best = _get(rows, "compact-tigor-bev", "IN-KA")["total"] / _get(rows, "compact-dzire-petrol", "IN-KA")["total"] - 1
    assert best <= cs.ICCT_BEV_VS_ICE["hatchback"][0] + 0.15             # 'up to 38 % lower' is reproduced
    be = [b for b in cs.breakevens(rows) if (b["state"], b["vs"]) == ("IN-KA", "petrol-E20")]
    assert all(b["km"] is not None and b["km"] < 50_000 for b in be)
