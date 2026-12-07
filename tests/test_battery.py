"""CS-B battery pack (engine/battery.py, ingestion/etl/greet_battery.py, validation/cs_b_battery.py): GREET
extraction, per-kWh consistency with the LCA engine, cell-origin arithmetic, end-of-life options, vehicle wiring
and the GREET benchmark."""
import numpy as np
import pytest

from engine import battery as b
from engine import uncertainty as unc
from ingestion.etl import greet

pytestmark = pytest.mark.skipif(not (greet.G1.exists() and greet.G2.exists()), reason="GREET workbooks absent")
SC = {"state": "IN-MH", "purchase_year": 2026, "functional_unit": "vehicle"}


@pytest.fixture(scope="module")
def svc():
    from api import service
    return service


@pytest.fixture(scope="module")
def system(svc):
    return svc._model()[0]


def test_greet_electricity_and_grids():
    from ingestion.etl import greet_battery as gb
    e = gb.electricity()
    assert e["cathode-nmc811"]["kwh_per_unit"] == pytest.approx(8.0, abs=0.05)
    assert e["cathode-lfp"]["kwh_per_unit"] == 0.0                  # hydrothermal LFP: heat only
    assert e["graphite"]["kwh_per_unit"] == pytest.approx(11.95, abs=0.05)
    assert e["cells"]["kwh_per_unit"] == pytest.approx(33.03, abs=0.05)
    assert (e["cathode-nmc811"]["grid"], e["graphite"]["grid"], e["cells"]["grid"]) == ("US", "China", "China")
    g = gb.greet_grid_kg_per_kwh()
    assert g["US"] == pytest.approx(0.397, abs=0.002) and g["China"] == pytest.approx(0.699, abs=0.002)


def test_greet_recycling():
    from ingestion.etl import greet_battery as gb
    r = gb.recycling()                                               # includes the sheet's own GHG rebuild check
    assert r["NMC811"]["burden_kg_per_kg_cells"] == pytest.approx(2.37, abs=0.01)
    assert r["LFP"]["burden_kg_per_kg_cells"] == pytest.approx(0.79, abs=0.01)
    assert r["LFP"]["yield"]["NiSO4"] == 0 and r["LFP"]["yield"]["CoSO4"] == 0 and r["LFP"]["yield"]["Li2CO3"] > 0
    assert r["NMC811"]["yield"]["NiSO4"] > r["NMC811"]["yield"]["CoSO4"] > 0
    assert set(r["virgin"]) == {"NiSO4", "CoSO4", "MnSO4", "Li2CO3"} and all(v > 0 for v in r["virgin"].values())


def test_cell_mass_plausible():
    for c in b.CHEMS:                                                # A-B-09: cell-to-pack mass ratio
        assert 0.5 < b.cell_kg_per_kwh(c) / sum(b.pack_kg_per_kwh(c).values()) < 0.75


def test_per_kwh_equals_engine(system):
    for c in b.CHEMS:
        x = b.pack_per_kwh(system, c, n=1)
        demand: dict[str, float] = {}
        for d in b.demand_by_group(system, b.flows_per_kwh(c)).values():
            for p, a in d.items():
                demand[p] = demand.get(p, 0.0) + a
        assert float(x["production"][0]) == pytest.approx(system.solve(demand).score("gwp100"), rel=1e-9)
        assert x["delta"] == {} and float(x["eol"]["net"][0]) == 0.0


def test_origin_delta_arithmetic():
    from ingestion.etl import greet_battery as gb
    e, gg = gb.electricity(), gb.greet_grid_kg_per_kwh()
    f = b.flows_per_kwh("NMC811")
    d = b.origin_delta(f, "domestic_assembly_imported_materials", "planned")
    assert set(d) == {"cell manufacturing"}
    assert d["cell manufacturing"] == pytest.approx(e["cells"]["kwh_per_unit"] * (b.india_ef(2026) - gg["China"]))
    d30 = b.origin_delta(f, "domestic_2030", "planned")
    ef = b.india_ef(2030)
    assert d30["cathode"] == pytest.approx(f["cathode-nmc811"] * e["cathode-nmc811"]["kwh_per_unit"] * (ef - gg["US"]))
    assert d30["anode"] == pytest.approx(f["graphite"] * e["graphite"]["kwh_per_unit"] * (ef - gg["China"]))
    acc, slow = (sum(b.origin_delta(f, "domestic_2030", s).values()) for s in ("accelerated", "slow"))
    assert acc < sum(d30.values()) < slow                            # a cleaner grid helps a domestic chain
    with pytest.raises(ValueError):
        b.origin_delta(f, "korea", "planned")


def test_eol_options(system):
    Q = unc.intensities(system, "gwp100", 200, unc.SEED)
    for c in b.CHEMS:
        cut = b.eol_per_kwh(system, c, "recycling", Q, method="cutoff")["net"]
        rec = b.eol_per_kwh(system, c, "recycling", Q)
        sl = b.eol_per_kwh(system, c, "second_life", Q)
        assert np.all(cut == 0)
        assert np.all(rec["burden"] > 0) and np.all(rec["net"] < 0)      # credits outweigh the hydromet burden
        assert np.all(sl["net"] < rec["net"])
        np.testing.assert_allclose(sl["net"] - rec["net"], sl["credit_second_life"])
        d2 = b.eol_per_kwh(system, c, "second_life", Q, d=0.2)["credit_second_life"]
        np.testing.assert_allclose(sl["credit_second_life"], 2 * d2)     # linear in D


def test_compare_paired(system):
    t = b.compare_all(system, n=200)
    assert len(t["runs"]) == len(b.CHEMS) * len(b.ORIGINS) * len(b.EOL)
    for (o, e), p in t["p_lfp_lower"].items():
        lf, nm = t["runs"][("LFP", o, e)]["total"], t["runs"][("NMC811", o, e)]["total"]
        assert p == pytest.approx(np.mean(lf < nm)) and 0 <= p <= 1
    # same draws for every case: the origin change is a constant shift
    a, z = t["runs"][("LFP", "imported_cells", "cutoff")]["total"], t["runs"][("LFP", "domestic_2030", "cutoff")]["total"]
    assert np.ptp(z - a) < 1e-9


def test_vehicle_cell_origin(svc):
    base = svc.assess("compact-tigor-bev", SC, uncertainty=False)
    dom = svc.assess("compact-tigor-bev", SC | {"cell_origin": "domestic_2030"}, uncertainty=False)
    st = lambda r, k: next(s["value"]["median"] for s in r["stages"] if s["stage"] == k)
    shift = st(dom, "components_battery") - st(base, "components_battery")
    veh = svc._vehicle("compact-tigor-bev")["vehicle"]
    per_kwh = sum(b.origin_delta(b.flows_per_kwh("LFP"), "domestic_2030", "planned").values())
    assert shift < 0 and shift == pytest.approx(veh["battery_kwh"] * per_kwh, rel=0.25)
    assert st(dom, "use_energy") == pytest.approx(st(base, "use_energy"))
    hev = [svc.assess("compact-city-ehev", SC | {"cell_origin": o}, uncertainty=False)["total"]["median"]
           for o in ("imported_cells", "domestic_2030")]
    assert hev[0] == pytest.approx(hev[1])                            # A-B-10
    with pytest.raises(ValueError):
        svc.assess("compact-tigor-bev", SC | {"cell_origin": "korea"}, uncertainty=False)


def test_greet_benchmark(system):
    from validation import cs_b_battery as cs
    bm = cs.benchmark(system)
    assert bm["greet"]["chem"] == "NMC622"
    assert bm["greet"]["kg_per_kwh"] == pytest.approx(67.2, abs=0.1)
    assert abs(bm["dev_reconciled"]) <= cs.TOL                       # PDF §4.5: within +/-15 % once explained


def test_api_battery():
    from fastapi.testclient import TestClient

    from api.main import app
    c = TestClient(app)
    r = c.post("/battery", json={"n_runs": 300})
    assert r.status_code == 200
    j = r.json()
    assert len(j["cases"]) == len(b.CHEMS) * len(b.ORIGINS) * len(b.EOL) and j["unit"] == "kg CO2e/kWh"
    assert {"chemistry", "cell_origin", "eol", "total", "production", "by_group", "eol_terms"} <= j["cases"][0].keys()
    assert len(j["p_lfp_lower"]) == len(b.ORIGINS) * len(b.EOL)
    cut = c.post("/battery", json={"eol_mode": "cutoff", "n_runs": 1}).json()
    assert all(x["eol_terms"]["net"] == 0 for x in cut["cases"])
    lo, hi = (c.post("/battery", json={"eol_options": ["second_life"], "second_life_displacement": d, "n_runs": 1})
              .json()["cases"][0]["total"]["median"] for d in (0.2, 0.6))
    assert hi < lo
    for bad in ({"chemistries": ["NCA"]}, {"eol_mode": "x"}, {"second_life_displacement": 2}, {"grid_scenario": "x"}):
        assert c.post("/battery", json=bad).status_code == 422, bad
