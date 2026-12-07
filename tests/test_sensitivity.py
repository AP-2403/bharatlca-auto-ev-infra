"""N4 data-gap ranking (PDF §4.4, Eq. 2; engine/sensitivity.py) and the grid pedigree badge (A-N1-15)."""
from itertools import pairwise

import numpy as np
import pytest

from ingestion.etl import greet

pytestmark = pytest.mark.skipif(not (greet.G1.exists() and greet.G2.exists()), reason="GREET workbooks absent")


@pytest.fixture(scope="module")
def model():
    from engine.sensitivity import CaseModel
    return CaseModel()


@pytest.fixture(scope="module")
def gaps():
    from engine.sensitivity import cs_a_gaps
    return cs_a_gaps()


def test_model_at_median_equals_deterministic(model):
    from api import service
    from engine import scenario as scn
    from engine import uncertainty as unc
    from engine.sensitivity import BASE
    assert np.allclose(model.intensities(model.t0, model.b0), unc.deterministic_intensities(model.system), rtol=1e-10)
    from engine.lifecycle import RHO_RANGE
    j = [p.name for p in model.params].index("use:rho")
    for i, c in enumerate(model.cars):
        u = np.full((1, len(model.params)), 0.5)          # lognormal medians = deterministic amounts
        lo, hi = RHO_RANGE[c.cls]
        u[0, j] = (c.rho0 - lo) / (hi - lo)               # triangular CDF at its mode (the default rho)
        lc = service._run(c.id, scn.resolve(BASE), 1)["lc"]
        assert model.evaluate(u)[0, i] == pytest.approx(float(lc["total"][0]), rel=1e-9), c.id


def test_groups_and_cost_classes(model, gaps):
    from engine.sensitivity import MAX_GROUPS, MIN_GROUPS, cost_class
    assert MIN_GROUPS <= len(gaps["groups"]) <= MAX_GROUPS                       # PDF: 20-50 grouped parameters
    assert {"use:rho", "fuel:petrol", "fuel:cng", "fuel:ethanol"} <= {p.group for p in model.params}
    for g in {p.group for p in model.params}:
        assert 1 <= int(cost_class(g)["cost_class"]) <= 5 and cost_class(g)["suggested_source"]


def test_sobol_respects_model_structure(gaps):
    by = gaps["sobol_by_car"]
    assert by["fuel:petrol"]["compact-tigor-bev"] == pytest.approx(0, abs=0.01)     # a BEV burns no fuel
    assert by["fuel:cng"]["compact-dzire-petrol"] == pytest.approx(0, abs=0.01)
    assert by["fuel:cng"]["compact-dzire-cng"] > 0.1
    assert by["use:rho"]["compact-tigor-bev"] > 0.3                              # rho is the BEV's only use-phase input
    assert by["lci:li-ion-cells-bev-greet-cn-2023"]["compact-dzire-petrol"] == pytest.approx(0, abs=0.01)


def test_ranking_is_eq2(gaps):
    from engine.gaprank import priority
    r = gaps["ranking"]
    assert [x["rank"] for x in r] == list(range(1, len(r) + 1))
    assert all(a["priority"] >= b["priority"] for a, b in pairwise(r))
    for x in r:
        assert x["priority"] == pytest.approx(priority(x["sobol_total"], x["dqi"], x["cost_class"]))
    assert {"use:rho", "fuel:petrol"} <= {x["parameter"] for x in r[:5]}


def test_grid_pedigree_badge():
    from api import service
    from engine import scenario as scn
    assert [scn.grid_temporal(y) for y in (2025, 2027, 2028, 2030, 2031, 2034, 2035, 2039, 2040)] == [1, 1, 2, 2, 3, 3, 4, 4, 5]
    use = {s["stage"]: s["value"] for s in service.assess("compact-tigor-bev", {"state": "IN-MH", "purchase_year": 2026},
                                                          uncertainty=False)["stages"]}["use_energy"]
    dq = use["dq"]
    assert 1.6 < dq["mean_dqi"] < 3.0 and dq["proxy_share"] == pytest.approx(1 - 1 / scn.grid_lc())


def test_api_gaps():
    from fastapi.testclient import TestClient

    from api.main import app
    c = TestClient(app)
    r = c.get("/quality/gaps", params={"top": 5}).json()
    assert len(r) == 5 and {"rank", "parameter", "sobol_total", "dqi", "cost_class", "priority",
                            "suggested_source"} <= r[0].keys()
    rb = c.get("/quality/gaps", params={"case_study": "CS-B", "top": 3})
    assert rb.status_code == 200 and len(rb.json()) == 3
    assert c.get("/quality/gaps", params={"case_study": "CS-C"}).status_code in (400, 422)


# ---------------------------------------------------------------------------------------------- CS-B (A-G-07)
@pytest.fixture(scope="module")
def bmodel():
    from engine.sensitivity import BatteryModel
    return BatteryModel()


def test_battery_model_at_median(bmodel):
    from engine import battery as b
    u = np.full((1, len(bmodel.params)), 0.5)             # lognormal medians; D at the middle of 0.2-0.6 = 0.4
    y = bmodel.evaluate(u)[0]
    for j, oid in enumerate(bmodel.output_ids):
        chem, eol = oid.split(" ", 1)
        x = b.pack_per_kwh(bmodel.system, chem, eol="cutoff" if eol == "cut-off" else "second_life", n=1)
        assert y[j] == pytest.approx(float(x["total"][0]), rel=1e-9), oid


def test_cs_b_gaps():
    from api import service
    from engine.sensitivity import MAX_GROUPS, MIN_GROUPS, cs_b_gaps
    r = cs_b_gaps()
    assert MIN_GROUPS <= len(r["groups"]) <= MAX_GROUPS
    top = [g["parameter"] for g in r["ranking"][:5]]
    assert "eol:second-life" in top and any(g.startswith("lci:cathode-") for g in top)
    assert all(0 <= g["sobol_total"] <= 1.05 for g in r["ranking"])
    assert service.gaps("CS-B", 3) == r["ranking"][:3]
