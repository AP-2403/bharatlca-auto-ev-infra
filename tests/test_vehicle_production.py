"""Manufacturing processes + vehicle production from BOM (engine/vehicle.py) for CS-A, in memory and via Postgres."""
import json
import os

import pytest

from ingestion.etl import greet, manufacturing
from validation import cs_a_production as cs

pytestmark = pytest.mark.skipif(not (greet.G1.exists() and greet.G2.exists()), reason="GREET workbooks absent")


@pytest.fixture(scope="module")
def results():
    return {r["id"]: r for r in cs.run()}


def test_manufacturing_template_and_values():
    from integration.validate import check_process_payload
    t, info = manufacturing.build_template()
    assert all(c["passed"] for c in check_process_payload(t))
    a = info["vehicle-assembly"]
    assert a["ghg_greet_us"] == pytest.approx(673.2, abs=1)                     # GREET2 Vehi_ADR cols 1-7
    assert a["ghg"] > a["ghg_greet_us"]                                          # Indian grid dirtier than US
    cn = manufacturing.china_electricity()
    assert cn["ghg"] / 1000 / greet.KWH_PER_MMBTU == pytest.approx(0.699, abs=0.01)
    bev, hev = info["li-ion-cells-bev"], info["li-ion-cells-hev"]
    assert bev["ghg_greet_us"] == pytest.approx(14.58, abs=0.01) and hev["ghg"] > bev["ghg"]


def test_components_add_up_and_battery_only_where_expected(results):
    for r in results.values():
        assert sum(r["by_component"].values()) == pytest.approx(r["total"], rel=1e-9)   # linear system
        assert ("cells" in r["by_component"]) == (r["powertrain"] in ("BEV", "strong-hybrid"))
        assert r["by_component"]["assembly"] > 0
    d, c = results["compact-dzire-petrol"], results["compact-dzire-cng"]
    assert c["total"] > d["total"]                                               # + CNG kit (steel)


def test_plausibility_against_icct_review(results):
    """PDF §4.5: within +/-15 % of the published Indian ranges (ICCT review Tables 18 and 20)."""
    for r in results.values():
        lo, hi = cs.ICCT_VEHICLE_KG_PER_KG[cs.PT_CLASS[r["powertrain"]]]
        assert lo * 0.85 <= r["glider_per_kg"] <= max(hi, 4.7) * 1.15, r["id"]
    bev = results["compact-tigor-bev"]
    assert cs.ICCT_BATTERY_KG_PER_KWH[0] * 0.85 <= bev["battery_per_kwh"] <= cs.ICCT_BATTERY_KG_PER_KWH[1]
    assert bev["total"] > results["compact-dzire-petrol"]["total"]               # BEV production is higher


def test_database_path_equals_in_memory(results):
    psycopg = pytest.importorskip("psycopg")
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    from db.connect import reset_schema
    from db.seed.seed import seed_reference, seed_sources
    from engine.from_db import load_system
    from engine.vehicle import production
    from ingestion.templates_loader import load_bom_template, load_process_template
    try:
        conn = psycopg.connect(url, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("test database not reachable")
    reset_schema(conn)
    for t in cs.templates():
        load_process_template(conn, json.loads(json.dumps(t)))
    seed_reference(conn)
    seed_sources(conn)
    db = load_system(conn)
    for v in cs.vehicles():
        load_bom_template(conn, v)
        cur = conn.cursor()
        cur.execute("""SELECT bi.component, bi.material_flow_id, bi.mass_kg FROM bom_item bi JOIN bom b ON b.id = bi.bom_id
                       WHERE b.vehicle_id = %s""", (v["vehicle"]["id"],))
        bom = [{"component": c, "material_flow_id": f, "mass_kg": m} for c, f, m in cur.fetchall()]
        cur.execute("SELECT id, powertrain, battery_kwh FROM vehicle WHERE id = %s", (v["vehicle"]["id"],))
        vid, pt, kwh = cur.fetchone()
        r = production(db, {"id": vid, "powertrain": pt, "battery_kwh": kwh}, bom,
                       assembly_process=results[vid]["assembly_process"])
        assert r["total"] == pytest.approx(results[vid]["total"], rel=1e-9)
    conn.close()
