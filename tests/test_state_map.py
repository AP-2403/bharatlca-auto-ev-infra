"""State map (PDF §3): boundary ETL (ingestion/etl/geo_states.py) and POST /map."""
import json

import numpy as np
import pytest

from ingestion.etl import geo_states, greet


@pytest.mark.skipif(not geo_states.RAW.with_suffix(".shp").exists(), reason="DataMeet shapefile absent")
def test_boundaries():
    from integration import geo
    fc = geo_states.build()
    check = fc.pop("_area_check")
    codes = [f["properties"]["code"] for f in fc["features"]]
    assert len(codes) == 36 == len(set(codes)) and all(c in geo.STATES for c in codes)
    assert {"IN-LA", "IN-DH", "IN-TG"} <= set(codes)                  # Ladakh, merged DNH-DD, Telangana
    assert all(abs(a / r - 1) < 0.05 for r, a in check.values())       # A-GEO-01
    ring = np.array(fc["features"][0]["geometry"]["coordinates"][0][0])
    assert geo_states.signed_area(ring) > 0                           # RFC 7946 outer ring counter-clockwise
    assert "CC BY 4.0" in fc["attribution"]
    if geo_states.OUT.exists():                                       # the committed file is this build
        assert json.loads(geo_states.OUT.read_text())["source_sha256"] == fc["source_sha256"]


def test_simplify_keeps_square():
    sq = np.array([[0, 0], [0, 1], [0.5, 1.0001], [1, 1], [1, 0], [0, 0]], float)
    assert len(geo_states.simplify(sq, 0.01)) == 5


@pytest.mark.skipif(not (greet.G1.exists() and greet.G2.exists()), reason="GREET workbooks absent")
def test_map_api():
    from fastapi.testclient import TestClient

    from api.main import app
    c = TestClient(app)
    g = c.post("/map", json={"metric": "grid_ef", "year": 2026}).json()
    assert g["metric"] == "grid_ef" and len(g["values"]) > 30
    assert all(v["value"] >= 0 for v in g["values"])
    p = c.post("/map", json={"metric": "p_bev_lower", "year": 2026, "alt_vehicle_id": "compact-dzire-petrol",
                             "n_runs": 200}).json()
    vals = {v["state"]: v["value"] for v in p["values"]}
    assert all(0 <= x <= 1 for x in vals.values()) and "IN-LD" not in vals      # no grid data: omitted, not filled
    assert vals["IN-KA"] > 0.9 > vals["IN-BR"]
    d = c.post("/map", json={"metric": "bev_minus_alt", "year": 2026, "alt_vehicle_id": "compact-dzire-petrol",
                             "n_runs": 200}).json()
    ka = next(v for v in d["values"] if v["state"] == "IN-KA")
    assert ka["p5"] < ka["value"] < ka["p95"] < 0
    assert c.post("/map", json={"metric": "p_bev_lower", "year": 2026}).status_code == 422
    assert c.post("/map", json={"metric": "nope", "year": 2026}).status_code == 422
