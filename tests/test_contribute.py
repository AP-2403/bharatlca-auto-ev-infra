"""Adding a dataset in five steps (PDF §5, ingestion/contribute.py): process (JSON), vehicle BOM (Excel) and grid
(Excel) submissions go template -> checks -> data-quality score -> reviewer approval -> release, every step is in the
audit log, and the released data reaches the engine without a code change."""
import io
import json
import os

import pytest

psycopg = pytest.importorskip("psycopg")

from ingestion import contribute as ct
from validation import cs_a_production as csp


@pytest.fixture(scope="module")
def conn(tmp_path_factory):
    url = os.environ.get("TEST_DATABASE_URL")          # never the dev database: the fixture wipes it
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    try:
        c = psycopg.connect(url, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("test database not reachable")
    from db.connect import reset_schema
    from db.seed.seed import seed_reference, seed_sources
    from ingestion.templates_loader import load_bom_template, load_process_template
    reset_schema(c)
    for t in csp.templates():
        load_process_template(c, t)
    seed_reference(c)
    seed_sources(c)
    for v in csp.vehicles():
        load_bom_template(c, v)
    d = tmp_path_factory.mktemp("contrib")
    old = os.environ.get("BHARATLCA_CONTRIB_DIR")
    os.environ["BHARATLCA_CONTRIB_DIR"] = str(d)
    ct.refresh_engine()
    yield c
    if old is None:
        os.environ.pop("BHARATLCA_CONTRIB_DIR")
    else:
        os.environ["BHARATLCA_CONTRIB_DIR"] = old
    ct.refresh_engine()
    c.close()


def _steel_provider() -> str:
    return next(p["id"] for t in csp.templates() for p in t["processes"] if p["reference_flow_id"] == "steel")


def _process_payload() -> dict:
    ped = {"reliability": 2, "completeness": 2, "temporal": 1, "geographic": 3, "technological": 2}   # A-INT-05
    src = {"id": "greet-2025-rev1", "title": "GREET 2025 Rev1", "publisher": "Argonne National Laboratory", "tier": 3,
           "licence": "GREET-public"}
    return {"template_version": "1.0", "submitter": "x", "sources": [src], "flows": [
        {"id": "test-bracket", "name": "Steel bracket (test)", "kind": "technosphere", "unit": "kg"}],
        "processes": [{"id": "test-bracket-in-2026", "name": "Steel bracket, pressed, India", "reference_flow_id":
                       "test-bracket", "reference_amount": 1, "reference_unit": "kg", "state_code": "IN-MH",
                       "year": 2026, "gapfill_level": 4, "exchanges": [
                           {"flow_id": "steel", "direction": "input", "amount": 1050, "unit": "g",
                            "provider_process_id": _steel_provider(), "pedigree": ped,
                            "provenance": {"source_id": "greet-2025-rev1", "page": "test", "quoted_span": "test"}}]}]}


def _xlsx(kind: str, sheets: dict[str, list[dict]], readme: dict | None = None) -> bytes:
    from openpyxl import load_workbook
    wb = load_workbook(ct.ROOT / "contracts" / "templates" / f"{kind}_template.xlsx")
    for name, rows in sheets.items():
        ws = wb[name]
        head = [str(c.value).rstrip("*") for c in ws[1]]
        for i, r in enumerate(rows, start=3):
            for j, h in enumerate(head, start=1):
                if h in r:
                    ws.cell(row=i, column=j, value=r[h])
    for cell, v in (readme or {}).items():
        wb["README"][cell] = v
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_process_five_steps(conn):
    s = ct.submit(conn, "process", _process_payload(), "Asha")
    assert s["status"] == "checks_passed", s["checks"]
    assert s["dq_proposed"] == pytest.approx(2.0)                       # step 3: mean pedigree
    with pytest.raises(ct.ContributeError, match="different person"):
        ct.decide(conn, s["id"], "asha", True)                          # four-eyes rule
    s = ct.decide(conn, s["id"], "Ravi", True)
    assert s["status"] == "approved" and s["dq_score"] == pytest.approx(2.0)
    with conn.cursor() as cur:
        cur.execute("SELECT status FROM process WHERE id = 'test-bracket-in-2026'")
        assert cur.fetchone()[0] == "approved"
        cur.execute("""SELECT pv.approver FROM exchange e JOIN provenance pv ON pv.id = e.provenance_id
                       WHERE e.process_id = 'test-bracket-in-2026'""")
        assert {r[0] for r in cur.fetchall()} == {"Ravi"}
    # duplicate id is caught at step 2
    again = ct.submit(conn, "process", _process_payload(), "Asha")
    assert again["status"] == "checks_failed"
    assert any(c["check"] == "unique_id" and not c["passed"] for c in again["checks"])


def test_bom_xlsx_and_grid_xlsx(conn):
    v = json.loads(json.dumps(csp.vehicles()[0]))
    veh = v["vehicle"] | {"id": "test-car", "name": "Test car", "source_id": v["vehicle"]["provenance"]["source_id"]}
    veh.pop("provenance")
    lines = [{k: b[k] for k in ("component", "material_flow_id", "mass_kg", "origin", "battery_id") if k in b}
             | {"source_id": b["provenance"]["source_id"]} for b in v["bom"]]
    data = _xlsx("bom", {"vehicle": [veh], "bom": lines})
    s = ct.submit(conn, "bom", ct.read_template("bom", "car.xlsx", data, "Asha"), "Asha")
    assert s["status"] == "checks_passed", [c for c in s["checks"] if not c["passed"]]
    assert s["dq_proposed"] is None
    with pytest.raises(ct.ContributeError, match="data-quality score"):
        ct.decide(conn, s["id"], "Ravi", True)                          # BOM: reviewer assigns (A-C-01)
    assert ct.decide(conn, s["id"], "Ravi", True, dq_score=2.5)["status"] == "approved"

    w = [{"profile": "depot", "hour": h, "w": (0.25 if 18 <= h < 22 else 0.0)} for h in range(24)]
    sy = [{"state_code": "Maharashtra", "year": 2020, "scenario": "historical", "ef_production": 0.80,
           "ef_consumption": 0.78, "td_loss": 0.15}]
    data = _xlsx("grid", {"state_year": sy, "charging_profile": w}, {"B3": "cea-co2-baseline-v22"})
    g = ct.submit(conn, "grid", ct.read_template("grid", "grid.xlsx", data, "Asha"), "Asha")
    assert g["status"] == "checks_passed", [c for c in g["checks"] if not c["passed"]]
    assert ct.decide(conn, g["id"], "Ravi", True, dq_score=2.0)["status"] == "approved"

    bad = ct.submit(conn, "grid", {"template_version": "1.0", "source_id": "cea-co2-baseline-v22",
                                   "charging_profile": w[:23]}, "Asha")
    assert bad["status"] == "checks_failed"


def test_release_reaches_engine(conn):
    r = ct.release(conn, "Asha", version="v0.9.0", notes="test")
    assert r["version"] == "v0.9.0" and len(r["submissions"]) == 3 and len(r["data_hash"]) == 64
    assert sorted(f.split("-")[0] for f in r["files"]) == ["bom", "grid", "process"]
    with pytest.raises(ct.ContributeError, match="nothing to release"):
        ct.release(conn, "Asha")
    with conn.cursor() as cur:
        cur.execute("SELECT status FROM process WHERE id = 'test-bracket-in-2026'")
        assert cur.fetchone()[0] == "released"
    s = ct.get(conn, r["submissions"][0])
    assert s["status"] == "released" and s["release_version"] == "v0.9.0"
    assert [x["action"] for x in s["steps"]] == ["1_template_submitted", "2_checks_run", "3_dq_scored", "4_approved",
                                                 "5_released"]
    # the engine sees the released data, no code change
    from engine import scenario as scn
    from engine.from_templates import system_from_templates
    sysm = system_from_templates(csp.templates())
    steel = sysm.solve({_steel_provider(): 1.0}).score("gwp100")
    assert sysm.solve({"test-bracket-in-2026": 1.0}).score("gwp100") == pytest.approx(1.05 * steel)
    assert "test-car" in {v["vehicle"]["id"] for v in csp.vehicles()}
    assert scn.charging("depot")[19] == pytest.approx(0.25)                 # the released profile replaced depot
    g = scn.grid_table()
    assert ((g["state_code"] == "IN-MH") & (g["year"] == 2020) & (g["scenario"] == "historical")).sum() == 1
    from api import service
    assert service._vehicle("test-car")["vehicle"]["name"] == "Test car"
    assert ct.list_releases(conn)[0]["version"] == "v0.9.0" and ct._next_version(conn.cursor()) == "v0.9.1"


def test_api_routes(conn, monkeypatch):
    from fastapi.testclient import TestClient

    from api import main
    monkeypatch.setattr(main, "connect", lambda: psycopg.connect(os.environ["TEST_DATABASE_URL"], autocommit=True))
    cl = TestClient(main.app)
    p = _process_payload()
    p["flows"][0]["id"] = "test-bracket-2"
    p["processes"][0] |= {"id": "test-bracket-2-in-2026", "reference_flow_id": "test-bracket-2"}
    r = cl.post("/contribute", data={"kind": "process", "submitter": "Meera"},
                files={"file": ("p.json", json.dumps(p).encode(), "application/json")})
    assert r.status_code == 201 and r.json()["status"] == "checks_passed", r.text
    sid = r.json()["id"]
    assert cl.get(f"/contribute/{sid}").json()["steps"][0]["action"] == "1_template_submitted"
    assert cl.post(f"/contribute/{sid}/decision", json={"decision": "approve", "reviewer": "Meera"}).status_code == 422
    assert cl.post(f"/contribute/{sid}/decision", json={"decision": "approve", "reviewer": "Ravi"}).json()["status"] \
        == "approved"
    rel = cl.post("/releases", json={"actor": "Meera"})
    assert rel.status_code == 201 and rel.json()["version"] == "v0.9.1"
    assert cl.get("/releases").json()[0]["submissions"] == [sid]
    assert cl.get("/contribute/999999").status_code == 404
    assert cl.post("/contribute", data={"kind": "process"}, files={"file": ("x.txt", b"x")}).status_code == 422
