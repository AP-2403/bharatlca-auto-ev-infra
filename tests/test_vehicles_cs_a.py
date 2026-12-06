"""CS-A vehicles: OEM specifications (tier 2) x GREET BOM structure (tier 3) -> BOM templates -> checks -> DB."""
import copy
import json
import os

import pytest

from ingestion.etl import bom_cs_a, greet, greet_car, icct_eol, vehicles_in
from integration.validate import check_bom_payload

RAW_OK = all(p.exists() for p in (vehicles_in.DZIRE, vehicles_in.TIGOR, vehicles_in.TIGOR_MANUAL, vehicles_in.CITY,
                                  greet.G2))
pytestmark = pytest.mark.skipif(not RAW_OK, reason="vehicle brochures / GREET absent")
SOURCES = {greet.SOURCE_ID, vehicles_in.DZIRE_SOURCE, vehicles_in.TIGOR_SOURCE, vehicles_in.CITY_SOURCE,
           vehicles_in.TIGOR_MANUAL_SOURCE}


@pytest.fixture(scope="module")
def tpl():
    out = bom_cs_a.templates()
    for t in out.values():
        t.pop("_meta")
    return out


def _flows(t):
    return {b["material_flow_id"]: "kg" for b in t["bom"]}


def test_oem_specs_read_from_documents():
    d, c, tg = vehicles_in.dzire(), vehicles_in.city(), vehicles_in.tigor_ev()
    assert d["petrol-E20"]["kerb_mass_kg"] == 940 and d["CNG"]["kerb_mass_kg"] == 1030
    assert d["petrol-E20"]["lab_energy"] == pytest.approx(1 / 25.15) and d["CNG"]["lab_energy"] == pytest.approx(1 / 35.63)
    assert c["strong-hybrid"]["kerb_mass_kg"] == 1294 and c["strong-hybrid"]["lab_energy"] == pytest.approx(1 / 27.26)
    assert tg["battery_kwh"] == 26 and tg["usable_kwh"] == 24 and tg["kerb_mass_kg"] == 1180
    assert tg["lab_energy"] == pytest.approx(24 / 315 / 0.85)                        # A-V-04


def test_greet_structure_is_complete():
    for p in greet_car.COLS:
        lines = greet_car.bom(p)
        assert sum(ln["mass_kg"] for ln in lines) == pytest.approx(greet_car.glider(p)["mass_kg"], rel=1e-3)
    assert greet_car.pack("LFP")["wh_per_kg"] < greet_car.pack("NMC811")["wh_per_kg"]


def test_templates_pass_bom_checks_and_balance_kerb_mass(tpl):
    assert set(tpl) == {"petrol-E20", "CNG", "strong-hybrid", "BEV"}
    for t in tpl.values():
        checks = check_bom_payload(t, _flows(t), SOURCES)
        assert all(c["passed"] for c in checks), [c for c in checks if not c["passed"]]
        assert sum(b["mass_kg"] for b in t["bom"]) == pytest.approx(t["vehicle"]["kerb_mass_kg"], rel=1e-4)
    bev = tpl["BEV"]
    pack = [b for b in bev["bom"] if b["component"] == "battery-pack"]
    assert sum(b["mass_kg"] for b in pack) == pytest.approx(26000 / greet_car.pack("LFP")["wh_per_kg"], rel=1e-4)
    assert all(b["battery_id"] for b in pack) and any(b["origin"] == "imported" for b in pack)
    cng_kit = [b for b in tpl["CNG"]["bom"] if b["component"] == "other" and b["material_flow_id"] == "steel"]
    assert cng_kit and cng_kit[0]["mass_kg"] == pytest.approx(90)


def test_checks_catch_bad_templates(tpl):
    t = copy.deepcopy(tpl["BEV"])
    t["vehicle"]["lab_energy"] = 90.0                                     # Wh/km typed as kWh/km
    assert any(c["check"] == "range" and not c["passed"] for c in check_bom_payload(t, _flows(t), SOURCES))
    t = copy.deepcopy(tpl["petrol-E20"])
    t["bom"][0]["mass_kg"] += 200                                         # mass balance broken
    assert any(c["check"] == "mass_balance" and not c["passed"] for c in check_bom_payload(t, _flows(t), SOURCES))
    t = copy.deepcopy(tpl["BEV"])
    for b in t["bom"]:
        b.pop("battery_id", None)
    assert any(c["check"] == "completeness" and not c["passed"] for c in check_bom_payload(t, _flows(t), SOURCES))
    t = copy.deepcopy(tpl["CNG"])
    t["vehicle"]["lab_energy_unit"] = "kWh/km"
    assert any(c["check"] == "unit" and not c["passed"] for c in check_bom_payload(t, _flows(t), SOURCES))
    assert any(c["check"] == "reference" and not c["passed"] for c in check_bom_payload(tpl["CNG"], {}, SOURCES))


@pytest.mark.skipif(not icct_eol.PDF.exists(), reason="ICCT ID-424 absent")
def test_eol_split_is_not_a_new_car_bom(tpl):
    s = icct_eol.read_split()
    assert s["mass_kg"] == 713 and sum(s["shares"].values()) == pytest.approx(1.0)
    plastic = {"plastic-average", "plastic-pp", "gfrp", "cfrp"}
    t = tpl["petrol-E20"]
    share = sum(b["mass_kg"] for b in t["bom"] if b["material_flow_id"] in plastic) / t["vehicle"]["kerb_mass_kg"]
    assert share > 2 * s["shares"]["plastic"]                             # A-EOL-01: old ELVs carry far less plastic


def test_load_into_database(tpl):
    psycopg = pytest.importorskip("psycopg")
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    from db.connect import reset_schema
    from ingestion.templates_loader import LoadError, load_bom_template
    try:
        conn = psycopg.connect(url, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("test database not reachable")
    reset_schema(conn)
    t = json.loads(json.dumps(tpl["BEV"]))
    with pytest.raises(LoadError):                                        # materials not catalogued yet
        load_bom_template(conn, t)
    cur = conn.cursor()
    for sid in SOURCES:
        cur.execute("INSERT INTO source (id, title, publisher, tier, licence) VALUES (%s,'t','p',2,'public-disclosure')", (sid,))
    for f in _flows(t):
        cur.execute("INSERT INTO flow (id, name, kind, unit) VALUES (%s,%s,'technosphere','kg')", (f, f))
    out = load_bom_template(conn, t)
    assert out["lines"] == len(t["bom"])
    cur.execute("SELECT sum(mass_kg), count(*) FILTER (WHERE battery_id IS NOT NULL) FROM bom_item WHERE bom_id = %s",
                (out["bom_id"],))
    total, n_bat = cur.fetchone()
    assert total == pytest.approx(1180, rel=1e-4) and n_bat > 0
    load_bom_template(conn, t)                                            # reload replaces, no duplicates
    cur.execute("SELECT count(*) FROM bom_item")
    assert cur.fetchone()[0] == len(t["bom"])
    conn.close()
