"""Materials templates (steel by route, aluminium) -> integration checks -> Postgres -> matrix LCA.

Needs the raw PDFs (data/raw/materials, data/raw/cea) and the test database; skipped otherwise.
"""
import json
import os

import pytest

from ingestion.etl import aluminium, ccts, mos_steel
from integration.validate import check_process_payload

HAVE = mos_steel.PDF.exists() and aluminium.LSE_PDF.exists() and all((ccts.RAW / n).exists() for n in ccts.DOCS)
pytestmark = pytest.mark.skipif(not HAVE, reason="materials raw PDFs absent")


@pytest.fixture(scope="module")
def al_inputs():
    return aluminium.inputs()


def test_aluminium_template_and_triangulation(al_inputs):
    v = al_inputs
    assert aluminium.SEC_RANGE[0] <= v["sec_mwh_per_t"] <= aluminium.SEC_RANGE[1]     # Round 1 Fig. 2 check
    c2g = aluminium.cradle_to_gate(v)
    assert abs(c2g / aluminium.LSE_TOTAL - 1) <= 0.15                                 # PDF §4.5 +/-15 %
    assert 18 <= c2g <= 24                                                             # NITI Aayog range
    t = aluminium.build_template(v)
    assert all(c["passed"] for c in check_process_payload(t))


def test_rejects_implausible_smelter_electricity(al_inputs):
    t = aluminium.build_template(al_inputs)
    smelter = next(p for p in t["processes"] if p["id"] == "aluminium-primary-in-2023")
    elec = next(e for e in smelter["exchanges"] if e["flow_id"] == "electricity-medium-voltage")
    elec["amount"] = 20.0                                                              # 20 kWh/kg
    assert not all(c["passed"] for c in check_process_payload(t))


def test_load_and_solve(al_inputs):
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
    reset_schema(conn)
    load_process_template(conn, json.loads(json.dumps(mos_steel.build_template())))
    load_process_template(conn, json.loads(json.dumps(aluminium.build_template(al_inputs))))
    seed_reference(conn)
    sysm = load_system(conn)
    al = sysm.solve({"aluminium-primary-in-2023": 1}).score("gwp100")     # per kg (SI reference)
    assert al == pytest.approx(aluminium.cradle_to_gate(al_inputs), rel=1e-3)
    bof = sysm.solve({"steel-crude-bf-bof-in-2023": 1}).score("gwp100")
    assert bof == pytest.approx(2.40, rel=1e-6)
    conn.close()
