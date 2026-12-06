"""GREET 2025 re-run with Indian electricity (gap-filling level 4, Round 1 PDF §5) -> template -> database."""
import json
import os

import pytest

from ingestion.etl import greet
from integration.validate import check_process_payload

pytestmark = pytest.mark.skipif(not (greet.G1.exists() and greet.G2.exists()), reason="GREET workbooks absent")

MATERIALS = {"glass-automotive", "rubber", "plastic-pp", "plastic-abs", "copper-wire"}


@pytest.fixture(scope="module")
def built():
    return greet.build_template()


def test_us_electricity_factor_and_ar6_gwps():
    x = greet.us_electricity()
    kg_kwh = x["ghg"] / 1000 / greet.KWH_PER_MMBTU
    assert kg_kwh == pytest.approx(0.397, abs=0.002)                       # GREET 2025 US mix
    # GREET 2025 GHG uses IPCC AR6 GWP100 (the same as db/seed/cf_ipcc_ar6_gwp100.csv)
    assert x["ghg"] == pytest.approx(x["co2"] + 29.8 * x["ch4"] + 273 * x["n2o"], rel=2e-3)


def test_india_electricity_is_cea_fy2023_24():
    x = greet.india_electricity()
    assert x["ef_kg_kwh"] == pytest.approx(0.727, abs=0.0005)              # CEA CO2 Baseline v22
    assert x["co2"] == pytest.approx(0.727 * 1000 * greet.KWH_PER_MMBTU, rel=1e-3)


def test_rerun_raises_every_material_by_its_electricity(built):
    _, res = built
    assert set(res) == MATERIALS
    x_us, x_in = greet.us_electricity(), greet.india_electricity()
    for r in res.values():
        assert 0.3 < r["elec_kwh_per_kg"] < 5
        # India grid is more carbon-intensive than the US mix -> the re-run is higher by about E x delta EF
        delta = r["elec_kwh_per_kg"] * (x_in["ef_kg_kwh"] - x_us["ghg"] / 1000 / greet.KWH_PER_MMBTU)
        assert r["ghg"] - r["ghg_greet_us"] == pytest.approx(delta, rel=0.05)
    assert res["copper-wire"]["ghg"] > res["plastic-pp"]["ghg"]


def test_template_passes_frozen_contract(built):
    t, _ = built
    assert all(c["passed"] for c in check_process_payload(t))
    assert {p["reference_flow_id"] for p in t["processes"]} == MATERIALS
    for p in t["processes"]:
        assert p["gapfill_level"] == 4 and p["state_code"] == "IN"
        for e in p["exchanges"]:
            assert e["provenance"]["source_id"] == greet.SOURCE_ID and e["provenance"]["quoted_span"]
            assert e["pedigree"]["geographic"] == 4                         # international proxy


def test_load_and_solve(built):
    psycopg = pytest.importorskip("psycopg")
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    from db.connect import reset_schema
    from db.seed.seed import seed_reference
    from engine.from_db import load_system
    from ingestion.templates_loader import load_process_template
    try:
        conn = psycopg.connect(url, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("test database not reachable")
    t, res = built
    reset_schema(conn)
    load_process_template(conn, json.loads(json.dumps(t)))
    seed_reference(conn)
    sysm = load_system(conn)
    for key, r in res.items():
        assert sysm.solve({f"{key}-greet-in-2023": 1}).score("gwp100") == pytest.approx(r["ghg"], rel=1e-3)
    conn.close()
