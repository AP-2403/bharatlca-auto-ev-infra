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
def client(monkeypatch):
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
    monkeypatch.setattr(main, "connect", lambda: psycopg.connect(url, autocommit=True))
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
    assert cl.post("/provenance/signoff", json={"source_id": src}).status_code == 422
    r = cl.post("/provenance/signoff", json={"source_id": src, "reviewer": "Ravi"}).json()
    assert r["values_approved"] == st[src]["n_values"]
    st = {r["source_id"]: r for r in cl.get("/provenance/signoff").json()}
    assert st[src]["n_approved"] == st[src]["n_values"] and st[src]["approvers"] == "Ravi"
    with c.cursor() as cur:
        cur.execute("SELECT actor, after->>'values_approved' FROM audit_log WHERE action = 'signoff_source'")
        assert cur.fetchone() == ("Ravi", str(r["values_approved"]))
