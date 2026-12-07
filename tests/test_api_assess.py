"""API: /vehicles, /assess, /compare, /grid/factors against the contract (deterministic n = 1 and Monte Carlo)."""
import pytest

from ingestion.etl import greet

pytestmark = pytest.mark.skipif(not (greet.G1.exists() and greet.G2.exists()), reason="GREET workbooks absent")
fastapi_testclient = pytest.importorskip("fastapi.testclient")


@pytest.fixture(scope="module")
def client():
    from api.main import app
    return fastapi_testclient.TestClient(app)


SC = {"state": "IN-MH", "purchase_year": 2026}


def test_vehicles(client):
    v = client.get("/vehicles").json()
    assert {x["powertrain"] for x in v} == {"petrol-E20", "CNG", "strong-hybrid", "BEV"}
    d = client.get("/vehicles/compact-tigor-bev").json()
    assert d["battery_kwh"] == 26 and d["bom"]
    assert client.get("/vehicles/nope").status_code == 404


def test_assess_matches_case_study(client):
    from validation import cs_a_lifecycle as cs
    ref = next(r for r in cs.run(states=("IN-MH",), years=(2026,), scenarios=("planned",)) if r["id"] == "compact-tigor-bev")
    r = client.post("/assess", json={"vehicle_id": "compact-tigor-bev", "scenario": SC, "uncertainty": False}).json()
    assert r["total"]["unit"] == "kg CO2e/km" and r["total"]["n"] == 1
    assert r["total"]["median"] * 1000 == pytest.approx(ref["g_per_km"])
    assert sum(s["value"]["median"] for s in r["stages"]) == pytest.approx(r["total"]["median"])
    assert {s["stage"] for s in r["stages"]} >= {"materials", "components_battery", "assembly", "use_energy"}
    assert 1 <= r["total"]["dq"]["mean_dqi"] <= 5 and 0 <= r["total"]["dq"]["proxy_share"] <= 1
    into_total = sum(lk["value"] for lk in r["sankey"]["links"] if lk["target"] == "total")
    assert into_total == pytest.approx(r["total"]["median"])
    veh = client.post("/assess", json={"vehicle_id": "compact-tigor-bev", "uncertainty": False,
                                       "scenario": SC | {"functional_unit": "vehicle"}}).json()
    assert veh["total"]["median"] == pytest.approx(ref["total"])


def test_assess_options_and_errors(client):
    base = client.post("/assess", json={"vehicle_id": "compact-dzire-petrol", "scenario": SC}).json()["total"]["median"]
    noluc = client.post("/assess", json={"vehicle_id": "compact-dzire-petrol",
                                         "scenario": SC | {"include_luc": False}}).json()["total"]["median"]
    assert noluc < base
    cbg = client.post("/assess", json={"vehicle_id": "compact-dzire-cng", "scenario": SC | {"cng_source": "cbg"}}).json()
    mix = client.post("/assess", json={"vehicle_id": "compact-dzire-cng", "scenario": SC}).json()
    assert cbg["total"]["median"] < mix["total"]["median"]
    assert client.post("/assess", json={"vehicle_id": "compact-tigor-bev",
                                        "scenario": SC | {"eol_mode": "cff"}}).status_code == 200      # N7
    assert client.post("/assess", json={"vehicle_id": "compact-tigor-bev",
                                        "scenario": SC | {"eol_mode": "landfill"}}).status_code == 422
    assert client.post("/assess", json={"vehicle_id": "compact-tigor-bev",
                                        "scenario": {"state": "IN-XX", "purchase_year": 2026}}).status_code == 422
    assert client.post("/assess", json={"vehicle_id": "compact-tigor-bev",
                                        "scenario": {"state": "IN-MH", "purchase_year": 2040}}).status_code == 422


def test_compare_breakeven(client):
    body = {"alternatives": [{"label": "BEV", "vehicle_id": "compact-tigor-bev", "scenario": SC | {"state": "IN-KA"}},
                             {"label": "petrol", "vehicle_id": "compact-dzire-petrol", "scenario": SC | {"state": "IN-KA"}}],
            "grid_scenarios": ["planned", "slow"], "n_runs": 300}
    r = client.post("/compare", json=body).json()
    assert len(r["results"]) == 4 and len(r["pairwise"]) == 2 and len(r["cumulative_curves"]) == 4
    pw = next(p for p in r["pairwise"] if p["grid_scenario"] == "planned")
    assert pw["p_a_lower"] == 1.0 and pw["p_breakeven_within_lifetime"] == 1.0
    be = pw["breakeven_km"]
    assert be["n"] == 300 and be["p5"] < be["median"] < 50_000 < be["p95"] * 2
    cv = r["cumulative_curves"][0]
    assert all(lo <= m <= hi for lo, m, hi in zip(cv["p5"], cv["median"], cv["p95"]))
    assert cv["p5"][-1] < cv["p95"][-1]
    assert client.post("/compare", json=body | {"n_runs": 0}).status_code == 422


def test_grid_factors(client):
    g = client.get("/grid/factors", params={"state": "IN-MH", "year_from": 2026, "year_to": 2030}).json()
    assert [x["year"] for x in g] == [2026, 2027, 2028, 2029, 2030]
    assert all(x["basis"] == "consumption" and 0 < x["td_loss"] < 1 for x in g)
    assert g[-1]["ef"] < g[0]["ef"]                                     # planned scenario declines
    assert len({x["state"] for x in client.get("/grid/factors", params={"year_from": 2026, "year_to": 2026}).json()}) > 30
    assert client.get("/grid/factors", params={"state": "IN-XX"}).status_code == 404
