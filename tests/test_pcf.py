"""N9 PCF summary export and supplier footprint summaries (exports/pcf.py)."""
import pytest
from fastapi.testclient import TestClient

from ingestion.etl import greet

pytestmark = pytest.mark.skipif(not greet.G2.exists(), reason="GREET absent")


@pytest.fixture(scope="module")
def client():
    from api.main import app
    return TestClient(app)


def test_components_sum_to_production(client):
    from api import service
    from engine import recycled
    from engine.vehicle import production
    from validation import cs_a_production as csp
    system = service._model()[0]
    for vid in ("compact-tigor-bev", "compact-dzire-petrol"):
        rows = client.get(f"/vehicles/{vid}/components").json()
        v = service._vehicle(vid)
        asm, _ = csp.assembly_process(vid, system.p_index)
        p = production(system, v["vehicle"], v["bom"], assembly_process=asm)
        rc = recycled.battery_delta(system, v["bom"], recycled.battery_share({"purchase_year": 2026}))
        assert sum(r["kg_co2e"] for r in rows) + p["by_component"]["assembly"] == pytest.approx(p["total"] + rc)
        assert all(0 <= r["indian_data_share"] <= 1 for r in rows)


def test_pcf_vehicle_and_component(client):
    r = client.get("/export/pcf/compact-tigor-bev")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    d = r.json()
    p = d["pcf"]
    assert p["declaredUnit"] == "kilogram" and p["unitaryProductAmount"] > 1000
    assert p["pCfIncludingBiogenic"] * p["unitaryProductAmount"] == pytest.approx(d["extensions"]["totalKgCo2e"])
    assert p["fossilGhgEmissions"] + p["otherBiogenicGhgEmissions"] + p["dLucGhgEmissions"] == pytest.approx(
        p["pCfIncludingBiogenic"])
    assert 0 < p["exemptedEmissionsPercent"] < 5 and p["primaryDataShare"] == 0
    b = client.get("/export/pcf/compact-tigor-bev", params={"component": "battery-pack"}).json()
    assert b["extensions"]["totalKgCo2e"] < d["extensions"]["totalKgCo2e"]
    assert client.get("/export/pcf/compact-tigor-bev", params={"component": "nope"}).status_code == 404
    assert client.get("/export/pcf/nope").status_code == 404


def test_gaps_csv(client):
    r = client.get("/quality/gaps.csv", params={"top": 3})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    lines = r.text.strip().splitlines()
    assert lines[0].startswith("rank,parameter,priority") and len(lines) == 4
