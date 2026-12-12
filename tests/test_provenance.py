"""Provenance (PDF §3): document hashes are stamped on every value, processes and exchanges can be browsed and traced,
and a reviewer's per-source sign-off sets the approver on every value of that source (logged)."""
import json
import os
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")

ROOT = Path(__file__).resolve().parents[1]


def test_document_register():
    from scripts import build_documents as bd
    assert bd.check() == []
    p = bd.primary()
    assert len(p) >= 30 and all(len(v) == 64 for v in p.values())
    assert p["icct-eol-india-2026"] == "3b3dc16e2e058a4e340dc6a850c4c821500e83a2441e25b8cfc32109ce85be32"


@pytest.fixture
def client(monkeypatch, tmp_path):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    try:
        c = psycopg.connect(url, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("test database not reachable")
    from db.connect import reset_schema
    from ingestion.templates_loader import load_process_template
    reset_schema(c)
    t = json.loads((ROOT / "data" / "templates" / "steel_routes_mos2024.json").read_text())
    load_process_template(c, t)
    from fastapi.testclient import TestClient

    from api import main
    from api.routers import provenance
    from ingestion import signoffs
    monkeypatch.setattr(provenance, "connect", lambda: psycopg.connect(url, autocommit=True))
    monkeypatch.setattr(signoffs, "FILE", tmp_path / "signoffs.csv")       # never the real data/signoffs.csv
    yield TestClient(main.app), c, t
    c.close()


def test_hash_stamped_browse_trace_signoff(client):
    cl, c, t = client
    from scripts.build_documents import primary
    with c.cursor() as cur:
        cur.execute("SELECT DISTINCT source_id, doc_sha256 FROM provenance")
        rows = cur.fetchall()
    assert rows and all(sha == primary().get(sid) for sid, sha in rows)
    pid = t["processes"][0]["id"]
    found = cl.get("/provenance/processes", params={"q": pid[:8]}).json()
    assert pid in {p["id"] for p in found}
    src = t["processes"][0]["exchanges"][0]["provenance"]["source_id"]
    assert {p["id"] for p in cl.get("/provenance/processes", params={"source": src}).json()}
    d = cl.get(f"/provenance/process/{pid}").json()
    assert d["exchanges"] and d["exchanges"][0]["source_id"]
    tr = cl.get(f"/provenance/exchange/{d['exchanges'][0]['exchange_id']}").json()
    assert tr["provenance"]["doc_sha256"] == primary()[tr["provenance"]["source"]["id"]]
    assert cl.get("/provenance/process/nope").status_code == 404
    st = {r["source_id"]: r for r in cl.get("/provenance/signoff").json()}
    assert st[src]["n_approved"] == 0 and st[src]["n_values"] > 0
    assert cl.post("/provenance/signoff", json={"reviewer": "Ravi"}).status_code == 422
    # the reviewer is the signed-in admin (tests/conftest.py ADMIN), not the name in the body (A-C-03)
    r = cl.post("/provenance/signoff", json={"source_id": src, "reviewer": "Ravi"}).json()
    assert r["values_approved"] == st[src]["n_values"] and r["reviewer"] == "Tests (#0)"
    st = {r["source_id"]: r for r in cl.get("/provenance/signoff").json()}
    assert st[src]["n_approved"] == st[src]["n_values"] and st[src]["approvers"] == "Tests (#0)"
    with c.cursor() as cur:
        cur.execute("SELECT actor, after->>'values_approved' FROM audit_log WHERE action = 'signoff_source'")
        assert cur.fetchone() == ("Tests (#0)", str(r["values_approved"]))


def test_signoff_survives_rebuild_until_values_change(client):
    """A-PV-02: the sign-off is kept in data/signoffs.csv and re-applied on rebuild while the values are unchanged."""
    cl, c, t = client
    from db.connect import reset_schema
    from ingestion import signoffs
    from ingestion.templates_loader import load_process_template
    src = t["processes"][0]["exchanges"][0]["provenance"]["source_id"]
    n = cl.post("/provenance/signoff", json={"source_id": src}).json()["values_approved"]
    rows = signoffs.read()
    assert [(r["source_id"], r["reviewer"], int(r["values_approved"])) for r in rows] == [(src, "Tests (#0)", n)]

    def rebuild(payload):
        reset_schema(c)
        load_process_template(c, payload)
        return signoffs.apply(c)
    assert rebuild(t)["applied"] == [(src, "Tests (#0)", n)]
    with c.cursor() as cur:
        cur.execute("SELECT count(*), count(approver) FROM provenance WHERE source_id = %s", (src,))
        assert cur.fetchone() == (n, n)
    changed = json.loads(json.dumps(t))
    changed["processes"][0]["exchanges"][0]["amount"] *= 1.01
    assert rebuild(changed) == {"applied": [], "stale": [src]}
    with c.cursor() as cur:
        cur.execute("SELECT count(approver) FROM provenance WHERE source_id = %s", (src,))
        assert cur.fetchone() == (0,)


def test_span_numbers_and_pages():
    from ingestion import provenance_check as pc
    assert pc.span_numbers("Aluminium: self-consumed 46098.77 of 52316.70 GWh (captive share 0.881)") == \
        ["46098.77", "52316.70"]
    assert pc.span_numbers("A-M-05: stoichiometric 1.889 t Al2O3/t Al | refining ~2.0 tCO2e/t") == ["2.0"]
    assert pc.span_numbers("Total Scope 1 1,31,407 in FY 2024") == ["1,31,407"]
    assert pc._pages("231; group (ESG Databook): 582, 583, 584") == [231, 582, 583, 584]
    assert pc._pages("91-92") == [91, 92]
    assert pc._pages("24-25; kerb mass: tml-tigor-ev-owner-manual-2024 p.235 (printed 226)") == [24, 25]
    assert pc._other_doc("24-25; kerb mass: tml-tigor-ev-owner-manual-2024 p.235") == ("tml-tigor-ev-owner-manual-2024",
                                                                                      [235])
