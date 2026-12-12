"""N3 verified AI curation (curation/): page selection, checks, triangulation, the Gemini client (no network: a fake
transport), cache and throttle, replay, gold-set scoring, and the review queue with its API."""
import json
import os

import pytest

from curation import checks as ck
from curation import extract as ex
from curation import gold, pipeline, spec

# BRSR Principle 6 as pdfplumber prints it (Maruti Suzuki FY 2025-26, p.163-164)
Q1 = ("PRINCIPLE 6 Businesses should respect and make efforts to protect and restore the environment\n"
      "1. Details of total energy consumption (in Joules or multiples) and energy intensity:\n"
      "Parameter FY 2025-26 FY 2024-25\n"
      "Total energy consumed (A+B+C+D+E+F) 7,738,000 6,918,000\n"
      "Energy intensity in terms of physical output (GJ/Vehicle Manufactured) 3.30 3.29\n")
Q7 = ("7. Provide details of greenhouse gas emissions (Scope 1 and Scope 2 emissions) & its intensity\n"
      "Total Scope 1 emissions tCO2e 297,556 250,608\n"
      "Total Scope 2 emissions tCO2e 350,024 362,194\n"
      "Total Scope 1 and Scope 2 emission intensity per rupee tCO2e/H crore 3.53 4.01\n"
      "Total Scope 1 and Scope 2 emission intensity in terms of tCO2e/ 0.28 0.29\n")
PAGES = ("cover", "Principle 6 mentioned in the chairman's letter: Scope 1 down", Q1, Q7, "Principle 7 ...")
DOC = {"sha256": "ab" * 32, "source_id": "msil-integrated-report-2025-26", "entity": "Maruti Suzuki India Ltd",
       "fy": "2025-26", "output": "vehicle", "path": "x.pdf"}


def _v(q, per, val, unit, span, output=None):
    return {"quantity": q, "period": f"FY {per}", "value": val, "unit": unit, "output": output, "quoted_span": span}


GOOD = {
    "BRSR P6 Q1": [_v("energy_total", "2025-26", 7738000, "GJ", "Total energy consumed (A+B+C+D+E+F) 7,738,000"),
                   _v("energy_total", "2024-25", 6918000, "GJ", "Total energy consumed (A+B+C+D+E+F) 7,738,000 6,918,000"),
                   _v("energy_intensity_physical", "2025-26", 3.30, "GJ/Vehicle Manufactured",
                      "(GJ/Vehicle Manufactured) 3.30", "Vehicle Manufactured"),
                   _v("energy_intensity_physical", "2024-25", 3.29, "GJ/Vehicle Manufactured",
                      "(GJ/Vehicle Manufactured) 3.30 3.29", "Vehicle Manufactured")],
    "BRSR P6 Q7": [_v("scope1", "2025-26", 297556, "tCO2e", "Total Scope 1 emissions tCO2e 297,556"),
                   _v("scope1", "2024-25", 250608, "tCO2e", "Total Scope 1 emissions tCO2e 297,556 250,608"),
                   _v("scope2", "2025-26", 350024, "tCO2e", "Total Scope 2 emissions tCO2e 350,024"),
                   _v("scope2", "2024-25", 362194, "tCO2e", "Total Scope 2 emissions tCO2e 350,024 362,194"),
                   _v("ghg_intensity_physical", "2025-26", 0.28, "tCO2e/vehicle",
                      "in terms of tCO2e/ 0.28", "Vehicle Manufactured"),
                   _v("ghg_intensity_physical", "2024-25", 0.29, "tCO2e/vehicle",
                      "in terms of tCO2e/ 0.28 0.29", "Vehicle Manufactured")],
}


class FakeLLM:
    name = "gemini"
    model_version = "fake-1"

    def __init__(self, by_table):
        self.by = by_table

    def extract(self, unit, doc):
        return {"values": json.loads(json.dumps(self.by.get(unit["table_ref"], []))), "model_version": "fake-1"}


def _units():
    return ex.select_units(PAGES)


def _get(rec, q, per):
    return next(i for i in rec["items"] if (i["quantity"], i["period"]) == (q, per))


def _failed(i):
    return {c["check"] for c in i["checks"] if not c["passed"]}


def test_page_selection_only_principle6_tables():
    u = _units()
    assert [(x["page"], x["table_ref"]) for x in u] == [(3, "BRSR P6 Q1"), (4, "BRSR P6 Q7")]
    assert spec.period("FY2025-26") == "2025-26" and spec.period("2024-2025") == "2024-25"
    assert spec.output("Vehicle Manufactured") == "vehicle" and spec.output("tcs") == "t crude steel"
    assert spec.output("Alumina Hydrate production") == "t alumina" and spec.output("tonne of aluminium") == "t aluminium"
    wrapped = ("x", "Principle 6:\nBusinesses should respect and make efforts to protect the environment\n" + Q1.split("\n", 1)[1])
    assert [u["table_ref"] for u in ex.select_units(wrapped)] == ["BRSR P6 Q1"]
    # heading only in the index, tables 50 pages on: found by the BRSR question itself (A-N3-10); a value-chain
    # table with the same rows but no question stays out
    index = ("PRINCIPLE 6: Businesses should respect ... 301",) + ("filler",) * 50
    annex = "BRSR Core attributes\nP6 E1- Details of total energy consumption (in Joules or multiples) Reasonable"
    late = index + (Q1.split("\n", 1)[1], Q7, "x", "Value chain partners\n" + Q7.split("\n", 1)[1], annex,
                    "Total Scope 1 emissions tCO2e 1 2")
    assert [(x["page"], x["table_ref"]) for x in ex.select_units(late)] == [(52, "BRSR P6 Q1"), (53, "BRSR P6 Q7")]
    assert ex.select_units(("annual report", "BRSR placed on the website", "Scope 1 targets")) == []


def test_clean_extraction_passes_every_check_and_balances():
    rec = pipeline.process(DOC, _units(), FakeLLM(GOOD), ex.RuleExtractor())
    assert rec["summary"] == {"units": 2, "calls": 2, "values": 10, "hard_failed": 0, "flagged": 0, "clean": 10,
                              "abstained": 0}
    e = _get(rec, "energy_total", "2025-26")
    assert {c["check"] for c in e["checks"]} == {"schema", "unit", "range", "verbatim_span", "value_in_span",
                                                 "balance", "extractor_agreement", "triangulation"}
    assert "in-report balance" in next(c for c in e["checks"] if c["check"] == "triangulation")["message"]


def test_rule_parser_reads_the_layout():
    r = ex.RuleExtractor()
    vals = {(v["quantity"], v["period"]): v["value"] for u in _units() for v in r.extract(u, DOC)["values"]}
    assert vals[("scope2", "2024-25")] == 362194 and vals[("ghg_intensity_physical", "2025-26")] == 0.28
    assert vals[("energy_intensity_physical", "2024-25")] == 3.29 and len(vals) == 10


def test_checks_catch_llm_errors():
    bad = json.loads(json.dumps(GOOD))
    bad["BRSR P6 Q7"][0]["value"] = 279556                      # transposed digits: not in the span, rule disagrees
    bad["BRSR P6 Q7"][2]["quoted_span"] = "Total Scope 2 emissions 350,024 tonnes"   # not verbatim
    bad["BRSR P6 Q7"][4] |= {"value": 3.53, "quoted_span": "per rupee tCO2e/H crore 3.53"}  # per-rupee row
    bad["BRSR P6 Q1"][0]["unit"] = "litres"                     # wrong unit
    del bad["BRSR P6 Q7"][5]                                    # abstains on one value
    rec = pipeline.process(DOC, _units(), FakeLLM(bad), ex.RuleExtractor())
    assert {"value_in_span", "extractor_agreement"} <= _failed(_get(rec, "scope1", "2025-26"))
    assert "verbatim_span" in _failed(_get(rec, "scope2", "2025-26"))
    assert "range" in _failed(_get(rec, "ghg_intensity_physical", "2025-26"))   # 3.53 t per vehicle: implausible
    assert "unit" in _failed(_get(rec, "energy_total", "2025-26"))
    assert rec["abstained"] == [{"quantity": "ghg_intensity_physical", "period": "2024-25"}]
    # neither year is complete (a bad unit, an abstention), so neither balances: right values are only flagged
    assert "balance" not in {c["check"] for c in _get(rec, "scope1", "2025-26")["checks"]}
    assert _failed(_get(rec, "scope1", "2024-25")) == {"triangulation"}
    assert rec["summary"]["hard_failed"] == 4


def test_balance_failure_and_single_source_flag():
    off = json.loads(json.dumps(GOOD))
    off["BRSR P6 Q1"][0] |= {"value": 6918000, "quoted_span": "7,738,000 6,918,000"}   # last year's total, right span
    rec = pipeline.process(DOC, _units(), FakeLLM(off))
    e = _get(rec, "energy_total", "2025-26")
    assert "balance" in _failed(e) and "triangulation" in _failed(e)
    lone = pipeline.process(DOC, _units()[1:], FakeLLM({"BRSR P6 Q7": GOOD["BRSR P6 Q7"][:1]}))
    t = next(c for c in lone["items"][0]["checks"] if c["check"] == "triangulation")
    assert not t["passed"] and t["severity"] == "flag" and "single source" in t["message"]


def test_triangulation_across_documents():
    other = [{"quantity": "scope1", "period": "2025-26", "value_canonical": 297600.0, "source_id": "next-report",
              "page": 12, "doc_fy": "2026-27", "publisher": "Maruti Suzuki India Ltd"},
             {"quantity": "scope1", "period": "2025-26", "value_canonical": 297556.0, "source_id": "same-brsr-again",
              "page": 40, "doc_fy": "2025-26", "publisher": "Maruti Suzuki India Ltd"}]
    rec = pipeline.process(DOC, _units()[1:], FakeLLM({"BRSR P6 Q7": GOOD["BRSR P6 Q7"][:1]}), others=other)
    t = next(c for c in rec["items"][0]["checks"] if c["check"] == "triangulation")
    assert t["passed"] and "next-report p.12" in t["message"] and "same-brsr-again" not in t["message"]


def test_no_plausibility_range_blocks():
    v = _v("ghg_intensity_physical", "2025-26", 0.5, "tCO2e/kWh", "in terms of tCO2e/ 0.28", "kWh of cells")
    c = {x["check"]: x for x in ck.check_value(v, Q7)}
    assert not c["range"]["passed"] and "add one first" in c["range"]["message"]
    assert ck.factor("scope1", "MT CO2e") == 1.0 and ck.factor("energy_total", "MWh") == pytest.approx(3.6)
    for u, f in [("Metric tonnes of CO2", 1), ("Metric tonnes of CO2 equivalent", 1), ("tCO₂e", 1),
                 ("'000 tCO2e", 1e3), ("Million tCO2e", 1e6), ("tonnes", 1)]:
        assert ck.factor("scope1", u) == pytest.approx(f), u
    for u, f in [("Gigajoules", 1), ("GJ", 1), ("Million GJ", 1e6), ("TJ", 1e3), ("lakh kWh", 1e5 * 0.0036),
                 ("in GJ", 1), ("Peta joules", 1e6)]:
        assert ck.factor("energy_total", u) == pytest.approx(f), u
    assert ck.factor("ghg_intensity_physical", "tCO2e/tcs") == 1.0
    with pytest.raises(Exception):      # noqa: B017 (pint raises several types)
        ck.factor("scope1", "litres")


# ---------------------------------------------------------------- Gemini client, cache, throttle
def _resp(values, status=200):
    return status, {"candidates": [{"content": {"parts": [{"text": json.dumps({"values": values})}]}}],
                    "modelVersion": "gemini-2.5-flash-001"}


class Clock:
    def __init__(self):
        self.t, self.slept = 0.0, []

    def sleep(self, s):
        self.slept.append(s)
        self.t += s

    def __call__(self):
        return self.t


def test_gemini_call_schema_cache_and_throttle(tmp_path):
    calls = []

    def post(url, body):
        calls.append(body)
        tr = "BRSR P6 Q1" if "table Q1" in body["contents"][0]["parts"][0]["text"] else "BRSR P6 Q7"
        return _resp(GOOD[tr])

    clk = Clock()
    th = ex.Throttle(rpm=6, rpd=100, state=tmp_path / "q.json", sleep=clk.sleep, clock=clk)
    g = ex.GeminiExtractor(key="k", throttle=th, post=post, cache_dir=tmp_path, sleep=clk.sleep)
    rec = pipeline.process(DOC, _units(), g, ex.RuleExtractor())
    assert len(calls) == 2 and rec["summary"]["clean"] == 10
    body = calls[0]
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["responseSchema"] == spec.response_schema()
    assert body["generationConfig"]["temperature"] == 0
    assert "never reads" not in body["contents"][0]["parts"][0]["text"] and Q1 in body["contents"][0]["parts"][0]["text"]
    assert clk.slept == [10.0]                                  # 6 a minute: 10 s between calls
    assert rec["calls"][0]["model_version"] == "gemini-2.5-flash-001"
    rec2 = pipeline.process(DOC, _units(), g)                    # cached by document hash: no new call
    assert len(calls) == 2 and all(c["cached"] for c in rec2["calls"])
    assert json.loads((tmp_path / "q.json").read_text()) == {__import__("datetime").date.today().isoformat(): 2}


def test_gemini_backoff_quota_and_errors(tmp_path):
    seq = [(429, {}), (503, {}), _resp(GOOD["BRSR P6 Q1"])]
    clk = Clock()
    g = ex.GeminiExtractor(key="k", post=lambda u, b: seq.pop(0), cache_dir=tmp_path, sleep=clk.sleep,
                           throttle=ex.Throttle(rpm=600, rpd=100, state=tmp_path / "q.json", sleep=clk.sleep, clock=clk))
    out = g.extract(_units()[0], DOC)
    assert len(out["values"]) == 4 and [s for s in clk.slept if s >= 1] == [2, 4]
    g2 = ex.GeminiExtractor(key="k", post=lambda u, b: (400, {"error": {"message": "bad"}}), cache_dir=tmp_path / "x",
                            throttle=ex.Throttle(rpm=600, rpd=100, state=tmp_path / "q2.json"))
    with pytest.raises(ex.ExtractionError, match="400"):
        g2.extract(_units()[0], DOC)
    g3 = ex.GeminiExtractor(key="k", post=lambda u, b: _resp([]), cache_dir=tmp_path / "y",
                            throttle=ex.Throttle(rpm=600, rpd=1, state=tmp_path / "q3.json"))
    rec = pipeline.process(DOC, _units(), g3)                    # daily cap 1: stops after the first table
    assert rec["status"] == "incomplete" and rec["summary"]["calls"] == 1 and "daily cap" in rec["notes"][0]
    with pytest.raises(ex.ExtractionError, match="GEMINI_API_KEY"):
        ex.GeminiExtractor(key="", cache_dir=tmp_path / "z").extract(_units()[0], DOC)


def test_replay_reproduces_a_recorded_run(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "RUNS", tmp_path)            # no other recorded runs to triangulate with
    rec = pipeline.process(DOC, _units(), FakeLLM(GOOD), ex.RuleExtractor())
    rec |= {"run_id": "r1", "extractor": "gemini", "second_extractor": "rule:brsr-p6-v1", "doc": DOC,
            "units": _units(), "model_version": "fake-1"}
    again = pipeline.replay(json.loads(json.dumps(rec)))
    assert again["summary"] == rec["summary"]
    assert [i["checks"] for i in again["items"]] == [i["checks"] for i in rec["items"]]
    assert any("FAIL" in line or "ok" in line for line in pipeline.log_lines(again))




def test_recheck_saves_new_checks_and_keeps_model_outputs(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "RUNS", tmp_path)
    rec = pipeline.process(DOC, _units(), FakeLLM(GOOD), ex.RuleExtractor())
    rec |= {"run_id": "r1", "extractor": "gemini", "second_extractor": "rule:brsr-p6-v1", "doc": DOC,
            "units": _units(), "model_version": "fake-1"}
    rec["items"][0]["checks"] = [{"check": "stale", "passed": False, "message": "", "severity": "hard"}]
    (tmp_path / "r1.json").write_text(json.dumps(rec))
    out = pipeline.recheck(tmp_path / "r1.json")
    saved = json.loads((tmp_path / "r1.json").read_text())
    assert saved["calls"] == json.loads(json.dumps(rec["calls"])) and "rechecked_at" in saved
    assert all(c["check"] != "stale" for c in saved["items"][0]["checks"]) and out["summary"] == saved["summary"]

# ---------------------------------------------------------------- gold set
def test_gold_scoring_with_cluster_bootstrap():
    def run(sha, vals):
        return {"run_id": sha, "extractor": "gemini", "doc": {"sha256": sha},
                "items": [{"quantity": q, "period": "2025-26", "value": v, "checks": []} for q, v in vals]}

    gold_rows = [{"doc_sha256": d, "quantity": q, "period": "2025-26", "value_a": v, "value_b": v, "value": v}
                 for d in ("d1", "d2") for q, v in (("scope1", 100.0), ("scope2", 200.0))]
    gold_rows[0]["value_b"] = 101.0
    runs = [run("d1", [("scope1", 100.0), ("scope2", 250.0)]), run("d2", [("scope1", 100.0)])]
    s = gold.score(gold_rows, runs, n_boot=200)
    assert s["documents"] == 2 and s["values"] == 4
    assert s["point"]["precision"] == pytest.approx(2 / 3) and s["point"]["recall"] == pytest.approx(0.5)
    assert s["point"]["abstention"] == pytest.approx(0.25) and s["labeller_agreement"] == pytest.approx(0.75)
    lo, hi = s["ci95"]["recall"]
    assert lo <= 0.5 <= hi and not s["meets_target"]
    rows = gold.template({"doc": DOC, "units": _units()})
    assert len(rows) == 10 and {r["value"] for r in rows} == {""}


# ---------------------------------------------------------------- review queue (database)
psycopg = pytest.importorskip("psycopg")


@pytest.fixture
def conn(monkeypatch, tmp_path):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    try:
        c = psycopg.connect(url, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("test database not reachable")
    from db.connect import reset_schema
    from db.seed.seed import seed_reference, seed_sources
    reset_schema(c)
    seed_sources(c)
    seed_reference(c)
    monkeypatch.setenv("BHARATLCA_CONTRIB_DIR", str(tmp_path))
    monkeypatch.setattr(pipeline, "RUNS", tmp_path / "runs")
    yield c
    c.close()


PED = {"reliability": 1, "completeness": 2, "temporal": 1, "geographic": 1, "technological": 2}


def _recorded(by=GOOD):
    rec = pipeline.process(DOC, _units(), FakeLLM(by), ex.RuleExtractor())
    return rec | {"run_id": "test-run", "doc": DOC, "units": _units(), "extractor": "gemini"}


def test_queue_decisions(conn):
    from curation import queue
    bad = json.loads(json.dumps(GOOD))
    bad["BRSR P6 Q7"][0]["value"] = 279556
    n = queue.load(conn, _recorded(bad))
    assert n == 10 and queue.load(conn, _recorded(bad)) == 0          # idempotent per run
    q = {(i["extracted"]["quantity"], i["extracted"]["period"]): i for i in queue.queue(conn)}
    wrong = q[("scope1", "2025-26")]
    assert wrong["hard_failed"]
    with pytest.raises(queue.ReviewError, match="failed checks cannot be approved"):
        queue.decide(conn, wrong["id"], "Meera", "approve", PED)
    assert queue.decide(conn, wrong["id"], "Meera", "re_extract", note="digits transposed")["status"] == "re_extract"
    ok = q[("scope1", "2024-25")]
    with pytest.raises(queue.ReviewError, match="pedigree"):
        queue.decide(conn, ok["id"], "Meera", "approve")
    with pytest.raises(queue.ReviewError, match="person"):
        queue.decide(conn, ok["id"], "gemini", "approve", PED)
    a = queue.decide(conn, ok["id"], "Meera", "approve", PED)
    assert a["status"] == "approved" and a["pedigree"] == PED and a["reviewer"] == "Meera"
    with pytest.raises(queue.ReviewError, match="only pending"):
        queue.decide(conn, ok["id"], "Ravi", "reject")
    with conn.cursor() as cur:
        cur.execute("SELECT action FROM audit_log WHERE object_type = 'review_item' AND object_id = %s ORDER BY id",
                    (str(ok["id"]),))
        assert [r[0] for r in cur.fetchall()] == ["n3_extracted", "n3_approved"]


def test_flag_needs_note_and_template_reaches_contribute(conn):
    from curation import queue
    from ingestion import contribute as ct
    queue.load(conn, _recorded())
    items = [i for i in queue.queue(conn) if i["extracted"]["period"] == "2025-26"]
    for i in items:
        queue.decide(conn, i["id"], "Meera", "approve", PED)
    r = queue.ready(conn)
    assert r == [{"entity": "Maruti Suzuki India Ltd", "period": "2025-26", "source_id": DOC["source_id"],
                  "quantities": r[0]["quantities"], "ready": True, "submission": None}]
    t = queue.to_template(conn, "Maruti Suzuki India Ltd", "2025-26")
    p = t["processes"][0]
    assert p["id"] == "vehicle-assembly-maruti-suzuki-india-ltd-n3-in-2025" and p["gapfill_level"] == 3
    amt = p["exchanges"][0]["amount"]
    assert amt == pytest.approx((297556 + 350024) / (7738000 / 3.30), abs=1e-6)      # ~0.276 t per vehicle
    assert p["exchanges"][0]["provenance"]["doc_sha256"] == DOC["sha256"]
    s = ct.submit(conn, "process", t, "Meera")
    assert s["status"] == "checks_passed", s
    # once sent, the year names its open submission (the API then refuses a second one); a rejected one frees it
    assert queue.open_submission(conn, "Maruti Suzuki India Ltd", "2025-26") == s["id"]
    assert queue.ready(conn)[0]["submission"] == s["id"]
    assert queue.open_submission(conn, "Maruti Suzuki India Ltd", "2024-25") is None
    assert queue.open_submission(conn, "Maruti Suzuki India Ltd", "not a year") is None
    with conn.cursor() as cur:
        cur.execute("UPDATE submission SET status = 'rejected', decided_at = now() WHERE id = %s", (s["id"],))
    assert queue.open_submission(conn, "Maruti Suzuki India Ltd", "2025-26") is None
    with conn.cursor() as cur:
        cur.execute("UPDATE submission SET status = 'checks_passed', decided_at = NULL WHERE id = %s", (s["id"],))
    # a flagged value (single source) needs a note
    lone = pipeline.process(DOC, _units()[1:], FakeLLM({"BRSR P6 Q7": GOOD["BRSR P6 Q7"][:1]}))
    queue.load(conn, lone | {"run_id": "lone", "doc": DOC, "units": _units()[1:], "extractor": "gemini"})
    f = next(i for i in queue.queue(conn) if i["run_id"] == "lone")
    assert f["flagged"] and not f["hard_failed"]
    with pytest.raises(queue.ReviewError, match="note"):
        queue.decide(conn, f["id"], "Meera", "approve", PED)
    assert queue.decide(conn, f["id"], "Meera", "approve", PED, "checked on p.164")["status"] == "approved"


def test_review_api(conn, monkeypatch):
    from fastapi.testclient import TestClient

    from api import main
    from api.routers import contribute, review
    from curation import queue
    for m in (review, contribute):           # the review queue, and what it sends into the contribute steps
        monkeypatch.setattr(m, "connect", lambda: psycopg.connect(os.environ["TEST_DATABASE_URL"], autocommit=True))
    rec = _recorded()
    queue.load(conn, rec)
    pipeline.RUNS.mkdir(parents=True)
    (pipeline.RUNS / "test-run.json").write_text(json.dumps(rec))
    cl = TestClient(main.app)
    q = cl.get("/review/queue").json()
    assert len(q) == 10 and all(not i["hard_failed"] for i in q)
    assert cl.get("/review/queue?status=bogus").status_code == 422
    r = cl.post(f"/review/{q[0]['id']}/decision", json={"decision": "approve", "reviewer": "Meera"})
    assert r.status_code == 422 and "pedigree" in r.json()["detail"]
    r = cl.post(f"/review/{q[0]['id']}/decision", json={"decision": "approve", "reviewer": "Meera", "pedigree": PED})
    assert r.status_code == 200 and r.json()["status"] == "approved"
    assert cl.post("/review/999999/decision", json={"decision": "reject", "reviewer": "M"}).status_code == 404
    runs = cl.get("/review/runs").json()
    assert runs[0]["run_id"] == "test-run" and runs[0]["summary"]["clean"] == 10
    rp = cl.get("/review/runs/test-run/replay").json()
    assert rp["summary"]["clean"] == 10 and rp["log"][0].startswith("test-run")
    assert cl.get("/review/runs/..%2Fx/replay").status_code == 404
    assert cl.get("/review/ready").json()[0]["ready"] is False
    assert cl.post("/review/contribute", json={"entity": "Maruti Suzuki India Ltd", "period": "2025-26",
                                                "submitter": "Meera"}).status_code == 422


def test_intensity_denominator_must_be_the_declared_output():
    from curation import checks as ck
    assert ck.denominator_ok("GJ/tcs", "t crude steel")[0]
    assert ck.denominator_ok("GJ/tonne", "t crude steel")[0]
    assert ck.denominator_ok("GJ per vehicle produced", "vehicle")[0]
    assert not ck.denominator_ok("GJ/vehicle", "t alumina")[0]
    assert not ck.denominator_ok("Metric tonnes of CO2 equivalent / FTE", "t alumina")[0]
    assert ck.denominator_ok("GJ/MAh", None)[0]
    assert ck.factor("ghg_intensity_physical", "Metric tonnes of CO2 equivalent per MAh") == 1.0


def test_period_and_unit_wordings_from_the_batch():
    from curation import checks as ck
    assert spec.period("FY 2026") == spec.period("FY26") == spec.period("FY 26") == "2025-26"
    assert spec.period("Current Financial Year", "2025-26") == "2025-26"
    assert spec.period("Previous Financial Year", "2025-26") == "2024-25"
    assert spec.period("Current Financial Year") is None
    for u in ("TCO₂e", "Million tonnes COe2", "Metric-Tonnes (CO eq.)", "tCO e", "Metric tonnes of CO2 equivalent"):
        assert ck.factor("scope1", u) in (1.0, 1e6), u
    assert ck.factor("energy_intensity_physical", "PJ/Million tonnes of crude steel") == pytest.approx(1.0)
    assert ck.denominator_ok("tCO e/ physical output", "vehicle")[0]
    assert ck.denominator_ok("GJ/MT of production", "t aluminium")[0]


def test_balance_picks_the_combination_that_balances():
    from curation import checks as ck

    def it(q, v, page=1):
        return {"quantity": q, "period": "2025-26", "value": v, "value_canonical": v, "page": page,
                "quoted_span": str(v), "checks": []}
    sub, total = it("energy_total", 474178.0, 2), it("energy_total", 2529526.0, 3)
    items = [sub, total, it("energy_intensity_physical", 170.54), it("scope1", 32862.0), it("scope2", 300264.0),
             it("ghg_intensity_physical", 22.46)]
    ck.balance(items)
    assert total["checks"][0]["passed"] and not sub["checks"][0]["passed"]
    assert "2.52953e+06" in sub["checks"][0]["message"]


def test_blank_gold_rows_are_not_scored():
    rec = pipeline.process(DOC, _units(), FakeLLM(GOOD), ex.RuleExtractor()) | {"run_id": "r", "doc": DOC, "extractor": "gemini"}
    blank = [r | {"period": spec.period(r["period"]), "value_a": None, "value_b": None, "value": None}
             for r in gold.template({"doc": DOC, "units": _units()})]
    assert gold.score(blank, [rec])["documents"] == 0
    done = [r | {"value": 7738000.0} if (r["quantity"], r["period"]) == ("energy_total", "2025-26") else r
            for r in blank]
    sc = gold.score(done, [rec])
    assert sc["documents"] == 1 and sc["values"] == 1
