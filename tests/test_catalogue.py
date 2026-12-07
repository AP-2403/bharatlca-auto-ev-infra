"""Material catalogue (ingestion/etl/catalogue.py): one producer per BOM material, GREET re-run checks, cut-off rule,
database load = in-memory solve."""
import json
import os

import pytest

from ingestion.etl import catalogue, greet

pytestmark = pytest.mark.skipif(not (greet.G1.exists() and greet.G2.exists()), reason="GREET workbooks absent")


@pytest.fixture(scope="module")
def built():
    return catalogue.build_template()


@pytest.fixture(scope="module")
def system(built):
    from engine.from_templates import system_from_templates
    t, _ = built
    up = catalogue.upstream_templates()
    return system_from_templates(up + [t]), catalogue.producers(up + [t])


def _vehicles():
    return [json.loads(p.read_text()) for p in sorted((catalogue.TEMPLATES / "vehicles").glob("*.json"))]


def test_steel_chain_rebuilds_greet_and_uses_indian_crude():
    s = catalogue.steel()
    assert sum(s["shares"].values()) == pytest.approx(1)
    assert 1.03 < s["crude_per_t"] < 1.12                   # GREET loss factors (hot rolling 1.031, cold rolling 1.054)
    assert s["greet_us_ghg"] / greet.SHORT_TON_KG / 1000 == pytest.approx(3.106, abs=0.002)   # Mat_Sum 'Virgin Steel'


def test_aluminium_and_plastics_structure():
    al = catalogue.aluminium()
    w, c = al["aluminium-wrought"], al["aluminium-cast"]
    assert sum(f["weight"] for f in w["forms"].values()) == pytest.approx(1)
    assert w["forms"]["sheet"]["ingot_ratio"] == pytest.approx(1.5482) and c["forms"]["cast"]["ingot_ratio"] == pytest.approx(1.045)
    assert c["primary_per_t"] == pytest.approx(1.045 * 0.2) and c["secondary_per_t"] == pytest.approx(1.045 * 0.8)
    pa = catalogue.plastic_average()
    assert sum(pa["mix"].values()) == pytest.approx(1) and len(pa["mix"]) == 16


def test_template_contract_and_one_producer_per_bom_flow(built, system):
    from integration.validate import check_process_payload
    t, _ = built
    up = catalogue.upstream_templates()
    flows = {f["id"]: f["unit"] for x in up + [t] for f in x["flows"]}
    sources = {s["id"] for x in up + [t] for s in x["sources"]}
    procs = {p["id"] for x in up for p in x["processes"]}
    assert all(c["passed"] for c in check_process_payload(t, flows, sources, procs))
    for p in t["processes"]:
        assert p["reference_unit"] == "kg" and p["state_code"] == "IN"
        for e in p["exchanges"]:
            assert e["provenance"]["quoted_span"]
    _, prod = system
    for v in _vehicles():
        assert {ln["material_flow_id"] for ln in v["bom"]} - set(prod) <= catalogue.CUT_OFF


def test_rerun_and_as_published_values(built, system):
    _, info = built
    sysm, prod = system
    x_us, x_in = greet.us_electricity(), greet.india_electricity()
    score = {f: sysm.solve({prod[f]: 1}).score("gwp100") for f in info}
    for f, r in info.items():
        if r["group"] in ("imported", "minor"):
            assert score[f] == pytest.approx(r["ghg_greet_us"], rel=1e-4)        # GREET as published, not re-run
    # steel = Indian BF-BOF crude x loss factor + GREET finishing re-run with Indian electricity
    s = info["steel"]
    d_ef = x_in["ef_kg_kwh"] - x_us["ghg"] / 1000 / greet.KWH_PER_MMBTU
    assert score["steel"] == pytest.approx(s["crude_per_kg"] * 2.40 + s["ghg"], rel=1e-4)
    assert 0.5 < s["ghg"] < 1.5                       # finishing stages re-run: US part 0.68 + electricity delta
    assert score["plastic-average"] - info["plastic-average"]["ghg_greet_us"] == pytest.approx(
        info["plastic-average"]["elec_kwh_per_kg"] * d_ef, rel=0.05)
    assert score["adhesives"] == pytest.approx(score["plastic-average"], rel=1e-9)
    assert score["copper"] == pytest.approx(sysm.solve({"copper-wire-greet-in-2023": 1}).score("gwp100"), rel=1e-9)
    # Indian primary aluminium (coal captive power) makes Indian aluminium more carbon-intensive than GREET's
    assert score["aluminium-wrought"] > info["aluminium-wrought"]["ghg_greet_us"]
    assert score["magnesium"] > 25                                               # SF6 / HFC-134a carried


def test_cut_off_rule_per_vehicle(built, system):
    """PDF Table 4: flows not re-run (minor) and flows cut off must each stay < 1 %, together < 5 %."""
    _, info = built
    sysm, prod = system
    for v in _vehicles():
        g = catalogue.vehicle_material_ghg(v["bom"], sysm, prod)
        tot = sum(g.values())
        minor = [x / tot for f, x in g.items() if info.get(f, {}).get("group") == "minor"]
        assert max(minor) < catalogue.CUTOFF_EACH and sum(minor) < catalogue.CUTOFF_TOTAL, v["vehicle"]["id"]
        mass = sum(ln["mass_kg"] for ln in v["bom"])
        cut = sum(ln["mass_kg"] for ln in v["bom"] if ln["material_flow_id"] in catalogue.CUT_OFF)
        assert cut / mass < catalogue.CUTOFF_EACH
        assert 3.0 < tot / mass < 6.0                                            # kg CO2e per kg vehicle, materials only


def test_database_solve_equals_in_memory(built, system):
    psycopg = pytest.importorskip("psycopg")
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    from db.connect import reset_schema
    from db.seed.seed import seed_reference, seed_sources
    from engine.from_db import load_system
    from ingestion.templates_loader import load_bom_template, load_process_template
    try:
        conn = psycopg.connect(url, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("test database not reachable")
    t, info = built
    sysm, prod = system
    reset_schema(conn)
    for x in catalogue.upstream_templates() + [t]:
        load_process_template(conn, json.loads(json.dumps(x)))
    seed_reference(conn)
    assert seed_sources(conn) > 0                            # OEM brochures etc. from data/sources.csv
    for v in _vehicles():
        load_bom_template(conn, v)                           # every BOM flow now exists in the DB (FK)
    db = load_system(conn)
    for f in info:
        assert db.solve({prod[f]: 1}).score("gwp100") == pytest.approx(sysm.solve({prod[f]: 1}).score("gwp100"), rel=1e-9)
    conn.close()
