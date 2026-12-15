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
    from api import service
    old_system = service._system(None)                                    # built before the release (B-01)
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
    assert service._system(None) is service._model()[0] and service._system(None) is not old_system
    assert ct.list_releases(conn)[0]["version"] == "v0.9.0" and ct._next_version(conn.cursor()) == "v0.9.1"


ASHA = {"id": 901, "email": "asha@example.org", "name": "Asha", "role": "admin", "provider": "password", "can_write": True}
RAVI = {"id": 902, "email": "ravi@example.org", "name": "Ravi", "role": "admin", "provider": "password", "can_write": True}


def _sign_in(who: dict | None) -> None:
    """Make the API see `who` as the signed-in admin, or nobody (None); the `cl` fixture removes the overrides."""
    from api import auth, main
    if who is None:
        def nobody():
            raise auth.HTTPException(401, "sign in as an admin to make changes")
        main.app.dependency_overrides[auth.require_admin] = nobody
        main.app.dependency_overrides[main._admin_or_none] = lambda: None
        return
    main.app.dependency_overrides[auth.require_admin] = lambda: who
    main.app.dependency_overrides[main._admin_or_none] = lambda: who


@pytest.fixture
def cl(conn, monkeypatch):
    from fastapi.testclient import TestClient

    from api import auth, main
    from api.routers import contribute, review, vault
    for m in (contribute, review, vault):
        monkeypatch.setattr(m, "connect", lambda: psycopg.connect(os.environ["TEST_DATABASE_URL"], autocommit=True))
    yield TestClient(main.app)
    main.app.dependency_overrides.pop(main._admin_or_none, None)
    main.app.dependency_overrides.pop(auth.require_admin, None)


def test_api_routes(cl):
    p = _process_payload()
    p["flows"][0]["id"] = "test-bracket-2"
    p["processes"][0] |= {"id": "test-bracket-2-in-2026", "reference_flow_id": "test-bracket-2"}
    _sign_in(ASHA)
    r = cl.post("/contribute", data={"kind": "process", "submitter": "Meera"},
                files={"file": ("p.json", json.dumps(p).encode(), "application/json")})
    assert r.status_code == 201 and r.json()["status"] == "checks_passed", r.text
    assert r.json()["submitter"] == "Asha (#901)"                  # the form's name is ignored (A-C-03)
    sid = r.json()["id"]
    assert cl.get(f"/contribute/{sid}").json()["steps"][0]["action"] == "1_template_submitted"
    # the same account cannot approve its own submission, whatever name it types (four-eyes, A-C-02)
    r = cl.post(f"/contribute/{sid}/decision", json={"decision": "approve", "reviewer": "Ravi"})
    assert r.status_code == 422 and "different" in r.json()["detail"]
    _sign_in(RAVI)
    r = cl.post(f"/contribute/{sid}/decision", json={"decision": "approve", "reviewer": "asha@example.org"})
    assert r.json()["status"] == "approved" and r.json()["reviewer"] == "Ravi (#902)"
    rel = cl.post("/releases", json={"actor": "Meera"})
    assert rel.status_code == 201 and rel.json()["version"] == "v0.9.1"
    assert cl.get("/releases").json()[0]["submissions"] == [sid]
    steps = {s["action"]: s["actor"] for s in cl.get(f"/contribute/{sid}").json()["steps"]}
    assert steps == {"1_template_submitted": "Asha (#901)", "2_checks_run": "system", "3_dq_scored": "system",
                     "4_approved": "Ravi (#902)", "5_released": "Ravi (#902)"}
    with psycopg.connect(os.environ["TEST_DATABASE_URL"]) as c, c.cursor() as cur:
        cur.execute("""SELECT DISTINCT pv.approver FROM exchange e JOIN provenance pv ON pv.id = e.provenance_id
                       WHERE e.process_id = 'test-bracket-2-in-2026'""")
        assert cur.fetchall() == [("Ravi (#902)",)]
    assert cl.get("/contribute/999999").status_code == 404
    assert cl.post("/contribute", data={"kind": "process"}, files={"file": ("x.txt", b"x")}).status_code == 422
    assert cl.post("/contribute", data={"kind": "nope"}, files={"file": ("x.json", b"{}")}).status_code == 422
    assert cl.post("/contribute", data={"kind": "process"}, files={"file": ("x.json", b"[1]")}).status_code == 422


def _counts() -> tuple[int, int, int]:
    with psycopg.connect(os.environ["TEST_DATABASE_URL"]) as c, c.cursor() as cur:
        cur.execute("SELECT (SELECT count(*) FROM submission), (SELECT count(*) FROM audit_log), "
                    "(SELECT count(*) FROM process)")
        return cur.fetchone()


def _form_process() -> dict:
    """A process payload shaped exactly as the Add data form builds it (web/src/db/add/payload.ts): an existing
    source copied from the database, one new product flow, an input of an existing flow from an existing provider,
    and an elementary output; every exchange with a pedigree and its page and quoted span."""
    with psycopg.connect(os.environ["TEST_DATABASE_URL"]) as c, c.cursor() as cur:
        cur.execute("SELECT id, title, publisher, tier, licence, url, year FROM source WHERE id = 'greet-2025-rev1'")
        sid, title, publisher, tier, licence, url, year = cur.fetchone()
        cur.execute("SELECT id, unit FROM flow WHERE kind = 'elementary' AND unit = 'kg' ORDER BY id LIMIT 1")
        co2 = cur.fetchone()[0]
    src = {"id": sid, "title": title, "publisher": publisher, "tier": tier, "licence": licence}
    src |= {k: v for k, v in (("url", url), ("year", year)) if v not in (None, "")}
    ped = {"reliability": 2, "completeness": 3, "temporal": 2, "geographic": 3, "technological": 2}
    prov = {"source_id": sid, "page": "12", "quoted_span": "1.05 kg steel per kg bracket"}
    return {"template_version": "1.0", "submitter": "", "sources": [src],
            "flows": [{"id": "form-bracket", "name": "Bracket made in the form", "kind": "technosphere", "unit": "kg"}],
            "processes": [{"id": "form-bracket-in-mh-2026", "name": "Bracket, pressed, Maharashtra",
                           "reference_flow_id": "form-bracket", "reference_amount": 1, "reference_unit": "kg",
                           "state_code": "IN-MH", "year": 2026, "gapfill_level": 4, "is_synthetic": False,
                           "exchanges": [
                               {"flow_id": "steel", "direction": "input", "amount": 1.05, "unit": "kg",
                                "provider_process_id": _steel_provider(), "pedigree": ped, "provenance": prov},
                               {"flow_id": co2, "direction": "output", "amount": 0.02, "unit": "kg",
                                "pedigree": ped, "provenance": prov | {"page": "13"}}]}]}


def _form_bom() -> dict:
    """A vehicle + BOM payload as the Add data form builds it."""
    v = csp.vehicles()[0]
    src = v["vehicle"]["provenance"]["source_id"]
    lines = [{"component": b["component"], "material_flow_id": b["material_flow_id"], "mass_kg": b["mass_kg"],
              "origin": b["origin"], "provenance": {"source_id": src, "page": "4"},
              **({"battery_id": b["battery_id"]} if b.get("battery_id") else {})} for b in v["bom"]]
    veh = {k: v["vehicle"][k] for k in ("segment", "powertrain", "kerb_mass_kg", "lab_energy", "lab_energy_unit")}
    veh |= {"id": "form-car", "name": "Car added in the form", "lab_cycle": "MIDC", "is_synthetic": False,
            "provenance": {"source_id": src, "page": "2"}}
    if v["vehicle"].get("battery_kwh"):
        veh["battery_kwh"] = v["vehicle"]["battery_kwh"]
    return {"template_version": "1.0", "submitter": "", "vehicle": veh, "bom": lines}


def _form_grid() -> dict:
    return {"template_version": "1.0", "submitter": "", "source_id": "cea-co2-baseline-v22",
            "state_year": [{"state_code": "IN-KA", "year": 2019, "scenario": "historical", "ef_production": 0.70,
                            "ef_consumption": 0.72, "td_loss": 0.14, "is_synthetic": False}]}


def test_check_saves_nothing_and_json_submit_works(cl):
    _sign_in(ASHA)
    for kind, payload in (("process", _form_process()), ("bom", _form_bom()), ("grid", _form_grid())):
        before = _counts()
        r = cl.post("/contribute/check", json={"kind": kind, "payload": payload})
        assert r.status_code == 200, r.text
        res = r.json()
        assert res["passed"], (kind, [c for c in res["checks"] if not c["passed"]])
        assert res["submitter"] == "Asha (#901)"
        assert _counts() == before                                       # nothing stored, nothing logged (A-C-05)
        if kind == "process":
            assert res["dq_proposed"] == pytest.approx(2.4)
        else:
            assert res["dq_proposed"] is None                            # reviewer assigns (A-C-01)
        r = cl.post("/contribute/json", json={"kind": kind, "payload": payload | {"submitter": "Someone else"}})
        assert r.status_code == 201 and r.json()["status"] == "checks_passed", r.text
        assert r.json()["submitter"] == "Asha (#901)"
        assert [c["check"] for c in r.json()["checks"]] == [c["check"] for c in res["checks"]]
        full = cl.get(f"/contribute/{r.json()['id']}/payload").json()
        assert full["payload"]["submitter"] == "Asha (#901)"
        if kind == "process":
            assert full["payload"]["processes"] == payload["processes"]
    # a failing template: the checks say why, and still nothing is stored
    bad = _form_process()
    bad["processes"][0]["exchanges"][0]["flow_id"] = "no-such-flow"
    before = _counts()
    res = cl.post("/contribute/check", json={"kind": "process", "payload": bad}).json()
    assert not res["passed"] and res["dq_proposed"] is None
    assert any(c["check"] == "reference" and not c["passed"] for c in res["checks"])
    assert _counts() == before


@pytest.mark.parametrize("body, status", [
    ({"kind": "car", "payload": {}}, 422),
    ({"kind": "process"}, 422),
    ({"kind": "process", "payload": [1, 2]}, 422),
    ([1, 2], 422),
])
def test_check_and_json_refuse_bad_requests(cl, body, status):
    for path in ("/contribute/check", "/contribute/json"):
        assert cl.post(path, json=body).status_code == status, (path, body)


def test_template_size_limit(cl):
    big = b'{"kind": "grid", "payload": {"x": "' + b"a" * ct.MAX_PAYLOAD_BYTES + b'"}}'
    for path in ("/contribute/check", "/contribute/json"):
        r = cl.post(path, content=big, headers={"content-type": "application/json"})
        assert r.status_code == 413, path
    r = cl.post("/contribute", data={"kind": "process"},
                files={"file": ("big.json", b" " * (ct.MAX_UPLOAD_BYTES + 1), "application/json")})
    assert r.status_code == 413


def test_options_come_from_the_schemas(cl):
    o = cl.get("/contribute/options").json()
    schema = json.loads((ct.ROOT / "contracts" / "templates" / "bom.schema.json").read_text())
    assert o["bom"]["components"] == schema["properties"]["bom"]["items"]["properties"]["component"]["enum"]
    from scripts.check_sources import ALLOWED
    assert set(o["licences"]) == ALLOWED and o["tiers"] == [1, 2, 3]
    assert [g["level"] for g in o["gapfill_levels"]] == [1, 2, 3, 4, 5]


def test_identity_for_review_vault_and_signoff_routes(cl, monkeypatch):
    """Every write route records the signed-in admin, never a name from the body (A-C-03)."""
    from api import main
    _sign_in(RAVI)
    seen = {}

    def fake(_c, *a):
        seen["args"] = a
        return {"ok": True}
    from curation import queue
    monkeypatch.setattr(queue, "decide", fake)
    assert cl.post("/review/1/decision", json={"decision": "reject", "reviewer": "Mallory"}).status_code == 200
    assert seen["args"][:2] == (1, "Ravi (#902)")
    assert cl.post("/review/1/decision", json={"reviewer": "Mallory"}).status_code == 422
    monkeypatch.setattr(queue, "to_template", lambda _c, e, p, s=None: _process_payload())
    calls = []
    monkeypatch.setattr(ct, "submit", lambda _c, kind, payload, who: calls.append(who) or {"id": 1})
    monkeypatch.setattr(queue, "open_submission", lambda _c, e, p: None)
    assert cl.post("/review/contribute", json={"entity": "E", "period": "2025-26", "submitter": "Mallory"}).status_code == 201
    monkeypatch.setattr(queue, "open_submission", lambda _c, e, p: 41)       # already sent and still open
    r = cl.post("/review/contribute", json={"entity": "E", "period": "2025-26"})
    assert r.status_code == 409 and r.json()["code"] == "duplicate" and "submission 41" in r.json()["detail"]
    assert calls == ["Ravi (#902)"]                                          # nothing new was created
    monkeypatch.setattr(queue, "open_submission", lambda _c, e, p: None)
    from ingestion import vault
    monkeypatch.setattr(vault, "to_template", lambda _c, key: _process_payload())
    assert cl.post("/vault/aggregates/contribute", json={"key": "k", "submitter": "Mallory"}).status_code == 201
    assert calls == ["Ravi (#902)", "Ravi (#902)"]
    assert cl.post("/vault/aggregates/contribute", json={"submitter": "Mallory"}).status_code == 422
    assert main.recorded_label(RAVI) == "Ravi (#902)"


def test_check_a_filled_file_without_saving(cl):
    """The Add data page's upload path: a filled Excel template is read and checked, nothing stored; the answer
    carries the payload as read, which /contribute/json then submits unchanged."""
    _sign_in(ASHA)
    sy = [{"state_code": "Kerala", "year": 2018, "scenario": "historical", "ef_production": 0.30,
           "ef_consumption": 0.62, "td_loss": 0.11}]
    data = _xlsx("grid", {"state_year": sy}, {"B3": "cea-co2-baseline-v22"})
    before = _counts()
    r = cl.post("/contribute/check", data={"kind": "grid"}, files={"file": ("grid.xlsx", data)})
    assert r.status_code == 200 and r.json()["passed"], r.text
    assert _counts() == before
    payload = r.json()["payload"]
    assert payload["state_year"][0]["year"] == 2018 and payload["submitter"] == "Asha (#901)"
    s = cl.post("/contribute/json", json={"kind": "grid", "payload": payload})
    assert s.status_code == 201 and s.json()["status"] == "checks_passed"
    assert cl.post("/contribute/check", data={"kind": "grid"}, files={"file": ("g.txt", b"x")}).status_code == 422
    assert cl.post("/contribute/check", data={"kind": "car"}, files={"file": ("g.json", b"{}")}).status_code == 422
    assert cl.post("/contribute/check", data={"kind": "grid"}).status_code == 422


def test_recorded_label_is_public_and_four_eyes_compares_accounts(cl):
    """A-C-03: the record names the account by display name and number, never the sign-in email; renaming an
    account does not let it approve its own submission (A-C-02)."""
    from api import main
    assert main.recorded_label(ASHA) == "Asha (#901)"
    assert main.recorded_label(ASHA | {"name": "asha@example.org"}) == "account (#901)"        # a name that is an email
    assert ct.same_person("Asha (#901)", "Someone else (#901)")
    assert not ct.same_person("Asha (#901)", "Asha (#903)")
    assert ct.same_person("Ravi", " ravi ")                                           # the command line's names
    _sign_in(ASHA)
    p = _process_payload()
    p["flows"][0]["id"] = "label-bracket"
    p["processes"][0] |= {"id": "label-bracket-in-2026", "reference_flow_id": "label-bracket"}
    sid = cl.post("/contribute/json", json={"kind": "process", "payload": p}).json()["id"]
    _sign_in(ASHA | {"name": "Renamed"})
    r = cl.post(f"/contribute/{sid}/decision", json={"decision": "reject"})
    assert r.status_code == 422 and "different" in r.json()["detail"]
    _sign_in(RAVI)
    assert cl.post(f"/contribute/{sid}/decision", json={"decision": "reject"}).json()["reviewer"] == "Ravi (#902)"
    _sign_in(None)
    assert "@" not in json.dumps(cl.get("/contribute").json())


def test_public_sees_approved_and_released_submissions_only(cl):
    """A-C-09 (A-DB-02): pending, failed and rejected submissions are for admins."""
    _sign_in(ASHA)
    sid = cl.post("/contribute/json", json={"kind": "grid", "payload": _form_grid() | {
        "state_year": [_form_grid()["state_year"][0] | {"state_code": "IN-GA", "year": 2016}]}}).json()["id"]
    assert cl.get(f"/contribute/{sid}").status_code == 200
    assert sid in [s["id"] for s in cl.get("/contribute").json()]
    _sign_in(None)
    assert cl.get(f"/contribute/{sid}").status_code == 404
    listed = cl.get("/contribute").json()
    assert listed and {s["status"] for s in listed} <= {"approved", "released"}
    assert cl.get("/contribute", params={"status": "checks_passed"}).json() == []
    released = next(s["id"] for s in listed if s["status"] == "released")
    assert cl.get(f"/contribute/{released}").json()["status"] == "released"
    assert cl.get(f"/contribute/{released}/payload").status_code == 401


def test_the_list_is_one_page_in_two_queries_and_the_same_as_each_record(cl, monkeypatch):
    """GET /contribute reads a page of submissions and their steps in two queries, whatever the page size (never
    one query per submission, never their templates), bounded by limit and offset; each entry equals GET
    /contribute/{id}; an unknown status is refused (422), not answered with an empty list."""
    from api.routers import contribute as routes
    _sign_in(ASHA)
    for year in (2011, 2012, 2013):
        cl.post("/contribute/json", json={"kind": "grid", "payload": _form_grid() | {
            "state_year": [_form_grid()["state_year"][0] | {"state_code": "IN-GA", "year": year}]}})
    executed = []
    real = routes.connect

    class Counting:
        def __init__(self):
            self.c = real()

        def __enter__(self):
            self.c.__enter__()
            return self

        def __exit__(self, *a):
            return self.c.__exit__(*a)

        def cursor(self):
            return CountingCursor(self.c.cursor())

    class CountingCursor:
        def __init__(self, cur):
            self.cur = cur

        def __enter__(self):
            self.cur.__enter__()
            return self

        def __exit__(self, *a):
            return self.cur.__exit__(*a)

        def execute(self, q, *a, **k):
            executed.append(q)
            return self.cur.execute(q, *a, **k)

        def __getattr__(self, name):
            return getattr(self.cur, name)
    monkeypatch.setattr(routes, "connect", Counting)
    _real_get = ct.get
    monkeypatch.setattr(ct, "get", lambda *a, **k: pytest.fail("one query per submission"))
    r = cl.get("/contribute")
    every = r.json()
    assert r.status_code == 200 and len(every) >= 3 and len(executed) == 2
    assert int(r.headers["x-total-count"]) == len(every)
    assert [s["id"] for s in every] == sorted((s["id"] for s in every), reverse=True)        # newest first
    assert all("payload" not in s for s in every)
    executed.clear()
    page = cl.get("/contribute", params={"limit": 2, "offset": 1})
    assert [s["id"] for s in page.json()] == [s["id"] for s in every[1:3]] and len(executed) == 2
    assert page.headers["x-total-count"] == str(len(every))
    assert cl.get("/contribute", params={"offset": 10_000}).json() == []
    monkeypatch.setattr(routes, "connect", real)
    monkeypatch.setattr(ct, "get", _real_get)
    for s in every[:3]:
        assert cl.get(f"/contribute/{s['id']}").json() == s
        assert s["created_at"].endswith("Z") and all(st["at"].endswith("Z") for st in s["steps"])
    for bad in ({"status": "weird"}, {"limit": 0}, {"limit": 5000}, {"offset": -1}):
        r = cl.get("/contribute", params=bad)
        assert r.status_code == 422 and r.json()["code"] == "invalid_input", bad


def test_upload_is_read_only_after_the_admin_check(cl, monkeypatch):
    """A-C-04: an anonymous upload is refused before its body is parsed, and an upload must state its size."""
    from starlette.requests import Request

    _sign_in(None)
    real_form = Request.form

    def no_form(*a, **k):
        raise AssertionError("the form was read before the admin check")
    monkeypatch.setattr(Request, "form", no_form)
    r = cl.post("/contribute", data={"kind": "process"}, files={"file": ("p.json", b"{}", "application/json")})
    assert r.status_code == 401
    monkeypatch.setattr(Request, "form", real_form)
    _sign_in(ASHA)

    def chunks():
        yield b"--x\r\nContent-Disposition: form-data; name=\"kind\"\r\n\r\ngrid\r\n--x--\r\n"
    r = cl.post("/contribute", content=chunks(), headers={"content-type": "multipart/form-data; boundary=x"})
    assert r.status_code == 411


def test_a_known_source_cannot_claim_another_tier(conn):
    """A-C-02: a source id already in the database keeps its stored tier, licence and publisher."""
    p = _process_payload()
    p["flows"][0]["id"] = p["processes"][0]["reference_flow_id"] = "tier-bracket"
    p["processes"][0]["id"] = "tier-bracket-in-2026"
    assert ct.check(conn, "process", p, "Asha")["passed"]
    better = json.loads(json.dumps(p))
    better["sources"][0]["tier"] = 1                                     # GREET is Tier 3 in the register
    better["processes"][0]["gapfill_level"] = 1
    better["processes"][0]["exchanges"][0]["pedigree"]["geographic"] = 1
    res = ct.check(conn, "process", better, "Asha")
    assert not res["passed"] and any(c["check"] == "gapfill" and not c["passed"] for c in res["checks"])
    relicensed = json.loads(json.dumps(p))
    relicensed["sources"][0]["publisher"] = "Someone else"
    res = ct.check(conn, "process", relicensed, "Asha")
    bad = [c for c in res["checks"] if not c["passed"]]
    assert not res["passed"] and bad[0]["check"] == "unique_id" and "publisher" in bad[0]["message"]


def test_synthetic_data_is_badged_and_never_signed_off(conn):
    """A-C-07 and PDF §5: synthetic test data passes the five steps, keeps no approver on its values, and a
    synthetic vehicle is badged as synthetic in the vehicle list, its detail and its result."""
    from api import service
    p = _process_payload()
    p["flows"][0]["id"] = p["processes"][0]["reference_flow_id"] = "syn-bracket"
    p["processes"][0] |= {"id": "syn-bracket-in-2026", "is_synthetic": True, "gapfill_level": 1}
    p["processes"][0]["exchanges"][0]["pedigree"]["geographic"] = 1      # allowed only because it is synthetic
    b = _form_bom()
    b["vehicle"] |= {"id": "syn-car", "name": "Made-up car", "is_synthetic": True}
    with conn.cursor() as cur:
        cur.execute("SELECT max(id) FROM provenance")
        prov0 = cur.fetchone()[0]
    for kind, payload in (("process", p), ("bom", b)):
        s = ct.submit(conn, kind, payload, "Asha")
        assert s["status"] == "checks_passed", [c for c in s["checks"] if not c["passed"]]
        assert ct.decide(conn, s["id"], "Ravi", True, dq_score=3.0)["status"] == "approved"
    with conn.cursor() as cur:
        cur.execute("SELECT count(*), count(approver) FROM provenance WHERE id > %s", (prov0,))
        n, approved = cur.fetchone()
    assert n > 0 and approved == 0
    ct.release(conn, "Ravi")
    assert {v["id"]: v["synthetic"] for v in service.vehicles("all")}["syn-car"] is True
    assert service.vehicle("syn-car")["synthetic"] is True
    assert not any(v["synthetic"] for v in service.vehicles("all") if v["id"] != "syn-car")
    r = service.assess("syn-car", {"state": "IN-MH", "purchase_year": 2026}, uncertainty=False)
    assert r["total"]["dq"]["synthetic"] is True
    assert {s["stage"]: s["value"].get("dq", {}).get("synthetic") for s in r["stages"]}["materials"] is True


def test_every_running_copy_agrees_on_grid_keys_and_the_release_hash(conn, tmp_path, monkeypatch):
    """A-C-08: a copy of the API with an empty contributed-data folder (hosted: /tmp of a fresh copy) still sees
    the released grid keys, and its release hash and folder cover every earlier release."""
    monkeypatch.setenv("BHARATLCA_CONTRIB_DIR", str(tmp_path / "fresh"))
    ct.refresh_engine()
    try:
        released = {"state_code": "Maharashtra", "year": 2020, "scenario": "historical", "ef_production": 0.8,
                    "ef_consumption": 0.78, "td_loss": 0.15}                  # released in v0.9.0
        res = ct.check(conn, "grid", _form_grid() | {"state_year": [released]}, "Asha")
        assert not res["passed"] and any(c["check"] == "unique_id" for c in res["checks"] if not c["passed"])
        # two pending submissions for one new key: the second approval is refused
        row = _form_grid()["state_year"][0] | {"state_code": "IN-GA", "year": 2017}
        a, b = (ct.submit(conn, "grid", _form_grid() | {"state_year": [row]}, "Asha") for _ in range(2))
        assert a["status"] == b["status"] == "checks_passed"
        ct.decide(conn, a["id"], "Ravi", True, dq_score=2.0)
        with pytest.raises(ct.ContributeError, match="already approved"):
            ct.decide(conn, b["id"], "Ravi", True, dq_score=2.0)
        assert not ct.check(conn, "grid", _form_grid() | {"state_year": [row]}, "Asha")["passed"]
        r = ct.release(conn, "Ravi")
        assert r["files"] == [f"grid-{a['id']}.json"]
        with conn.cursor() as cur:
            cur.execute("SELECT id, template_kind FROM submission WHERE status = 'released'")
            every = {f"{k}-{i}.json" for i, k in cur.fetchall()}
        assert {f.name for f in (tmp_path / "fresh").iterdir()} == every     # earlier releases too
        assert r["data_hash"] == ct.data_hash()                              # the folder reproduces the hash
    finally:
        monkeypatch.undo()
        ct.refresh_engine()


def test_a_fresh_hosted_copy_loads_every_released_template(conn, tmp_path, monkeypatch):
    """A-DEP-07: a new copy (empty /tmp) writes all released templates from the database before it calculates."""
    monkeypatch.setenv("BHARATLCA_CONTRIB_DIR", str(tmp_path / "new-copy"))
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, template_kind FROM submission WHERE status = 'released'")
            every = {f"{k}-{i}.json" for i, k in cur.fetchall()}
        assert set(ct.sync_released(conn)) == every
        assert {f.name for f in (tmp_path / "new-copy").iterdir()} == every
        assert set(ct.sync_released(conn)) == every                         # safe to repeat
    finally:
        monkeypatch.undo()
        ct.refresh_engine()


def test_a_damaged_workbook_gets_a_plain_answer():
    with pytest.raises(ct.ContributeError, match="not a readable Excel workbook"):
        ct.read_template("process", "filled.xlsx", b"this is not a zip file", "Asha")


# ---------------------------------------------------------------- flags for the reviewer (A-C-10, A-C-11, A-C-12)
def _like_catalogue(ref: str, new_id: str, times: float = 1.0, flows: bool = False) -> dict:
    """A copy of the catalogue process that makes `ref`, under a new id, with its CO2 multiplied."""
    t = next(t for t in csp.templates() if any(p["reference_flow_id"] == ref for p in t["processes"]))
    p = json.loads(json.dumps(next(p for p in t["processes"] if p["reference_flow_id"] == ref)))
    p["id"] = new_id
    for e in p["exchanges"]:
        if e["flow_id"] == "co2-fossil-air":
            e["amount"] *= times
    return {"template_version": "1.0", "submitter": "x", "sources": t["sources"], "flows": t["flows"] if flows else [],
            "processes": [p]}


def test_outlier_is_flagged_and_needs_a_reviewer_note(conn):
    from integration import plausibility
    same = ct.check(conn, "process", _like_catalogue("plastic-pp", "pp-same-test"), "Asha")
    assert same["passed"] and not plausibility.flags(same["checks"])
    assert any(c["check"] == "outlier" and c["passed"] and "compared" in c["message"] for c in same["checks"])

    s = ct.submit(conn, "process", _like_catalogue("plastic-pp", "pp-outlier-test", 10), "Asha")
    flagged = plausibility.flags(s["checks"])
    assert s["status"] == "checks_passed", s["checks"]           # a flag does not refuse the template
    assert [c["check"] for c in flagged] == ["outlier"] and "more than twice the highest" in flagged[0]["message"]
    with pytest.raises(ct.ContributeError, match="write a note"):
        ct.decide(conn, s["id"], "Ravi", True)
    with pytest.raises(ct.ContributeError, match="write a note"):
        ct.decide(conn, s["id"], "Ravi", True, note="   ")
    done = ct.decide(conn, s["id"], "Ravi", True, note="A different plant with its own boiler; checked with the sender.")
    assert done["status"] == "approved" and "different plant" in done["note"]
    with conn.cursor() as cur:        # leave nothing approved behind: a later release would publish this test value
        cur.execute("DELETE FROM process WHERE id = 'pp-outlier-test'")
        cur.execute("UPDATE submission SET status = 'rejected' WHERE id = %s", (s["id"],))

    low = ct.check(conn, "process", _like_catalogue("plastic-pp", "pp-low-test", 0.1), "Asha")
    assert low["passed"] and "less than half the lowest" in plausibility.flags(low["checks"])[0]["message"]


def test_new_ranges_refuse_impossible_process_values():
    from integration.validate import RANGES, check_process_payload
    for t in csp.templates():                                    # the catalogue itself is inside every range
        assert not [c for c in check_process_payload(t) if c["check"] == "range" and not c["passed"]]
    assert len(RANGES) >= 7
    t = _like_catalogue("steel-crude", "steel-crude-impossible-test", 10, flows=True)
    bad = [c for c in check_process_payload(t) if not c["passed"]]
    assert [c["check"] for c in bad] == ["range"] and "A-INT-06" in bad[0]["message"] and "severity" not in bad[0]


def test_quote_check_reads_the_cited_page(conn, tmp_path, monkeypatch):
    from integration import plausibility
    pdf = tmp_path / "report.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    monkeypatch.setattr(plausibility, "_documents", lambda: {"greet-2025-rev1": pdf})
    monkeypatch.setattr(plausibility, "_page_texts",
                        lambda path, pages: "Steel used per bracket 1.05 kg, of 12,340 t made" if list(pages) == [12] else "")
    p = _process_payload()
    p["flows"][0]["id"] = p["processes"][0]["reference_flow_id"] = "quote-bracket"      # ids no other test uses
    p["processes"][0]["id"] = "quote-bracket-in-2026"
    prov = p["processes"][0]["exchanges"][0]["provenance"]
    prov |= {"page": "12", "quoted_span": "1.05 kg of 12,340 t"}
    ok = plausibility.quotes("process", p)
    assert [(c["passed"], c["message"][:7]) for c in ok] == [(True, "1 quote")]
    prov["quoted_span"] = "1.05 kg of 99,999 t"
    bad = plausibility.quotes("process", p)
    assert plausibility.flags(bad) == bad and "99,999" in bad[0]["message"] and "page 12" in bad[0]["message"]
    r = ct.check(conn, "process", p, "Asha")
    assert r["passed"], [c for c in r["checks"] if not c["passed"]]
    assert [c["check"] for c in plausibility.flags(r["checks"])] == ["quote"]
    prov["page"] = "see annex"                                   # no page number: not checked, said so, no flag
    skipped = plausibility.quotes("process", p)
    assert skipped[0]["passed"] and "1 not checked" in skipped[0]["message"]
