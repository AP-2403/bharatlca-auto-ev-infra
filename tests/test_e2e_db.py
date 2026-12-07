"""Day 1 'done when': sample data loads end to end through the schema.

template JSON -> checks -> Postgres -> engine -> result equal to the hand calculation.
Skipped when no database is reachable (CI provides one as a service).
"""
import json
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")

import os

from db.connect import reset_schema
from db.seed.seed import seed_reference
from engine.from_db import load_system
from ingestion.templates_loader import LoadError, load_process_template

SAMPLE = json.loads((Path(__file__).resolve().parent.parent / "db/seed/sample_synthetic.json").read_text())


@pytest.fixture
def conn():
    url = os.environ.get("TEST_DATABASE_URL")   # never the dev database: the fixture wipes it
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    try:
        c = psycopg.connect(url, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("test database not reachable")
    reset_schema(c)
    yield c
    c.close()


def test_sample_end_to_end(conn):
    out = load_process_template(conn, SAMPLE)
    assert out["exchanges"] == 6
    assert seed_reference(conn) == 2   # co2 + ch4 fossil exist in the sample

    cur = conn.cursor()
    cur.execute("SELECT state_code FROM process WHERE id = 'toy-electricity-mh'")
    assert cur.fetchone()[0] == "IN-MH"                     # name normalised to ISO code
    cur.execute("SELECT amount FROM exchange WHERE process_id = 'toy-steel-sheet' AND flow_id = 'co2-fossil-air'")
    assert cur.fetchone()[0] == pytest.approx(2000)          # per 1 t reference ...
    cur.execute("SELECT reference_amount FROM process WHERE id = 'toy-steel-sheet'")
    assert cur.fetchone()[0] == pytest.approx(1000)          # ... reference stored as 1000 kg
    cur.execute("SELECT count(*) FROM exchange WHERE provenance_id IS NULL")
    assert cur.fetchone()[0] == 0                            # provenance on every value

    r = load_system(conn).solve({"toy-body-in-white": 1})
    assert r.score("gwp100") == pytest.approx(800 + 0.3 * 29.8)


def test_bad_template_rolls_back(conn):
    bad = json.loads(json.dumps(SAMPLE))
    bad["processes"][2]["exchanges"][0]["unit"] = "kWh"     # steel in kWh
    with pytest.raises(LoadError):
        load_process_template(conn, bad)
    cur = conn.cursor()
    cur.execute("SELECT count(*) FROM process")
    assert cur.fetchone()[0] == 0


def test_candidates_stored_side_by_side(conn):
    """PDF §5: conflicting sources kept side by side; DB engine = template engine (selected value, widened GSD)."""
    import copy
    import math

    from engine.from_templates import system_from_templates
    p = copy.deepcopy(SAMPLE)
    ex = p["processes"][0]["exchanges"][0]
    alt = {"amount": ex["amount"] * 1.3, "unit": ex["unit"], "provenance": dict(ex["provenance"]),
           "pedigree": {k: 1 for k in ex["pedigree"]}}
    ex["candidates"] = [alt]
    load_process_template(conn, p)
    seed_reference(conn)
    with conn.cursor() as cur:
        cur.execute("SELECT amount, selected FROM exchange_candidate ORDER BY id")
        rows = cur.fetchall()
    assert len(rows) == 2 and [s for _, s in rows].count(True) == 1
    db = {e.id: e for e in load_system(conn).exchanges}
    tpl = system_from_templates([p], cfs={})
    first_db = min(db.values(), key=lambda e: e.id)
    first_tpl = tpl.exchanges[0]
    assert first_db.amount == pytest.approx(first_tpl.amount) and first_db.sigma_ln == pytest.approx(first_tpl.sigma_ln)
    assert math.isclose(first_db.amount, next(a for a, sel in rows if sel))
    assert math.isclose(first_db.amount, max(a for a, _ in rows))   # the all-1 pedigree candidate (x1.3) wins
