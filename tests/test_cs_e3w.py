"""e-3W case (validation/cs_e3w.py): BOMs match the kerb masses, the deterministic run is consistent, ITF benchmark."""
from functools import cache

import pytest

from validation import cs_e3w as e


@cache
def _system():
    from engine.from_templates import system_from_templates
    from validation import cs_a_production as csp
    return system_from_templates(csp.templates())


def test_templates_match_kerb_mass_and_battery():
    ts = e.templates()
    assert set(ts) == {"e3w-treo-bev", "e3w-auto-cng"}
    for t in ts.values():
        assert sum(b["mass_kg"] for b in t["bom"]) == pytest.approx(t["vehicle"]["kerb_mass_kg"], abs=0.05)
        assert all(b["provenance"]["source_id"] and b["mass_kg"] > 0 for b in t["bom"])
    bev = ts["e3w-treo-bev"]
    assert bev["vehicle"]["battery_kwh"] == 7.37 and any(b["material_flow_id"] == "cathode-lfp" for b in bev["bom"])
    assert ts["e3w-auto-cng"]["vehicle"]["lab_energy"] == pytest.approx(1 / 29.5, rel=1e-4)


def test_deterministic_life_cycle_near_itf_and_e3w_lower():
    system, ts = _system(), e.templates()
    s = e.scenario("IN-MH", 2026, "planned")
    g = {}
    for vid, t in ts.items():
        lc = e.run_one(system, t, s, n=1)
        assert lc["total"][0] == pytest.approx(sum(v[0] for v in lc["stages"].values()))
        assert lc["cumulative"][0, -1] == pytest.approx(lc["total"][0])
        g[vid] = lc["total"][0] / e.LIFETIME_KM * 1000.0
    assert g["e3w-treo-bev"] < g["e3w-auto-cng"]
    # within +/-30 % of ITF's Intended Policy Scenario (different grid factor and fuel data; a plausibility check)
    assert g["e3w-auto-cng"] == pytest.approx(e.ITF["CNG"]["g_vkm"], rel=0.3)
    assert g["e3w-treo-bev"] == pytest.approx(e.ITF["BEV"]["g_vkm"], rel=0.3)


def test_render_small_run():
    r = e.run(n_runs=20, states=("IN-KA",), years=(2026,), grid_scenarios=("planned",))
    md = e.render(r)
    assert "Benchmark: ITF" in md and "Karnataka" in md and 0 <= r["rows"][0]["p_bev_lower"] <= 1


def test_compare_page_path_for_three_wheelers():
    """The Compare page's e-3W case: /vehicles?case=e-3W and /compare go through api.service with the profile."""
    from fastapi.testclient import TestClient

    from api.main import app
    cl = TestClient(app)
    assert {v["id"] for v in cl.get("/vehicles").json()} >= {"compact-tigor-bev"}
    assert not any(v["id"].startswith("e3w-") for v in cl.get("/vehicles").json())      # CS-A stays four cars
    e3 = cl.get("/vehicles", params={"case": "e-3W"}).json()
    assert {v["id"] for v in e3} == {"e3w-treo-bev", "e3w-auto-cng"} and all(v["case"] == "e-3W" for v in e3)
    body = {"alternatives": [{"label": v["name"], "vehicle_id": v["id"], "scenario": {"state": "IN-MH",
                                                                                      "purchase_year": 2026}}
                             for v in e3], "grid_scenarios": ["planned"], "n_runs": 50}
    r = cl.post("/compare", json=body)
    assert r.status_code == 200, r.text
    res = {x["label"]: x["result"] for x in r.json()["results"]}
    for x in res.values():
        assert x["scenario"]["lifetime_km"] == e.LIFETIME_KM and x["scenario"]["real_world_factor"] == 1.0
    bev = next(v["name"] for v in e3 if v["id"] == "e3w-treo-bev")
    cng = next(v["name"] for v in e3 if v["id"] == "e3w-auto-cng")
    assert res[bev]["total"]["median"] < res[cng]["total"]["median"]
