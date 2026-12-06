"""Steel by route (Ministry of Steel roadmap 2024) -> filled process template -> database."""
import json
import os

import pytest

from ingestion.etl import mos_steel
from integration.pedigree import Pedigree, gsd
from integration.validate import check_process_payload

pytestmark = pytest.mark.skipif(not mos_steel.PDF.exists(), reason="MoS roadmap PDF absent")


@pytest.fixture(scope="module")
def template():
    return mos_steel.build_template()


def test_route_values_and_national_check():
    r, avg, page = mos_steel.read_route_intensities()
    assert page == 52 and avg == 2.54
    assert (r["bf-bof"]["low"], r["bf-bof"]["high"]) == (2.20, 2.60)
    assert r["scrap-eaf"]["mid"] < r["gas-dri-eaf"]["mid"] < r["bf-bof"]["mid"] < r["coal-dri-if"]["mid"]
    assert mos_steel.national_average(r) == pytest.approx(avg, rel=0.005)     # A-M-02 rebuild


def test_template_passes_frozen_contract(template):
    assert all(c["passed"] for c in check_process_payload(template))
    assert len(template["processes"]) == 5
    for p in template["processes"]:
        ex = p["exchanges"][0]
        assert ex["provenance"]["table_ref"] == "Table 1.7" and ex["provenance"]["quoted_span"]
    # the Table 1.7 range is the 95% interval of the basic uncertainty: U_b = sqrt(high/low)
    bof = next(p for p in template["processes"] if p["tech_route"] == "BF-BOF")["exchanges"][0]
    assert bof["basic_uncertainty"] == pytest.approx((2.6 / 2.2) ** 0.5, abs=1e-4)
    assert gsd(Pedigree(**bof["pedigree"]), bof["basic_uncertainty"]) > 1.0


def test_template_loads_into_database(template):
    psycopg = pytest.importorskip("psycopg")
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    from db.connect import reset_schema
    from ingestion.templates_loader import load_process_template
    try:
        conn = psycopg.connect(url, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("test database not reachable")
    reset_schema(conn)
    out = load_process_template(conn, json.loads(json.dumps(template)))
    assert out["exchanges"] == 5
    cur = conn.cursor()
    cur.execute("SELECT amount FROM exchange WHERE process_id = 'steel-crude-bf-bof-in-2023'")
    assert cur.fetchone()[0] == pytest.approx(2400.0)              # kg CO2 ...
    cur.execute("SELECT reference_amount FROM process WHERE id = 'steel-crude-bf-bof-in-2023'")
    assert cur.fetchone()[0] == pytest.approx(1000.0)              # ... per 1000 kg crude steel
    cur.execute("SELECT count(*) FROM exchange WHERE provenance_id IS NULL")
    assert cur.fetchone()[0] == 0
    conn.close()
