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
                  "quantities": r[0]["quantities"], "ready": True, "submission": None, "conflict": False}]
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


def _steel_run(source_id, s1, s2, gi, energy=None, ei=None, entity="Tata Steel Ltd", per="2025-26"):
    """A recorded run of a steel maker's BRSR with every check passed (no checks to fail)."""
    vals = [("scope1", s1, "tCO2e", None), ("scope2", s2, "tCO2e", None),
            ("ghg_intensity_physical", gi, "tCO2e/tcs", "t crude steel")]
    if energy:
        vals += [("energy_total", energy, "GJ", None), ("energy_intensity_physical", ei, "GJ/tcs", "t crude steel")]
    items = [{"entity": entity, "quantity": q, "period": per, "value": x, "unit": u, "output": out,
              "value_canonical": x, "quoted_span": f"{q} {x}", "extractor": "gemini", "page": 118,
              "table_ref": "BRSR P6 Q7", "model_version": "fake-1", "checks": []} for q, x, u, out in vals]
    return {"run_id": f"run-{source_id}", "doc": {"source_id": source_id, "sha256": "cd" * 32}, "items": items}


def test_steel_maker_template_and_documents_that_disagree(conn):
    """A-N3-15, A-N3-16: a steel maker becomes a crude-steel process; two documents with different figures are
    never mixed in one template."""
    from curation import queue
    from ingestion import contribute as ct
    iar, brsr = "tata-steel-iar-2025-26", "tata-steel-brsr-2025-26"
    queue.load(conn, _steel_run(iar, 64_000_000, 5_000_000, 3.1, 600_000_000, 30.0))
    for i in queue.queue(conn):
        queue.decide(conn, i["id"], "Meera", "approve", PED)
    r = queue.ready(conn)
    assert [(d["source_id"], d["ready"], d["conflict"]) for d in r] == [(iar, True, False)]
    p = queue.to_template(conn, "Tata Steel Ltd", "2025-26")["processes"][0]
    assert p["id"] == "steel-crude-tata-steel-ltd-n3-in-2025" and p["reference_flow_id"] == "steel-crude"
    assert p["reference_unit"] == "t" and p["gapfill_level"] == 3 and "A-N3-15" in p["tech_route"]
    assert p["exchanges"][0]["amount"] == pytest.approx(69_000_000 / (600_000_000 / 30.0), abs=1e-6)   # 3.45 t/t
    # the stand-alone BRSR reports another boundary: the year is listed once per document, and neither is guessed
    queue.load(conn, _steel_run(brsr, 78_000_000, 6_000_000, 2.7))
    for i in queue.queue(conn):
        queue.decide(conn, i["id"], "Meera", "approve", PED)
    r = queue.ready(conn)
    assert [(d["source_id"], d["ready"], d["conflict"]) for d in r] == [(brsr, True, True), (iar, True, True)]
    with pytest.raises(queue.ReviewError, match="choose the document"):
        queue.to_template(conn, "Tata Steel Ltd", "2025-26")
    with pytest.raises(LookupError):
        queue.to_template(conn, "Tata Steel Ltd", "2025-26", "msil-integrated-report-2025-26")
    t = queue.to_template(conn, "Tata Steel Ltd", "2025-26", brsr)
    x = t["processes"][0]["exchanges"][0]
    assert x["amount"] == pytest.approx(2.7) and x["provenance"]["source_id"] == brsr and t["sources"][0]["id"] == brsr
    s = ct.submit(conn, "process", t, "Meera")
    assert s["status"] == "checks_passed", s
    assert {d["submission"] for d in queue.ready(conn)} == {s["id"]}      # one open submission for the company-year
    # other sectors still wait for a mapping
    queue.load(conn, _steel_run(iar, 10, 5, 1.0, entity="Some Cement Ltd") | {"run_id": "cem"})
    for i in queue.queue(conn):
        if i["extracted"]["entity"] == "Some Cement Ltd":
            queue.decide(conn, i["id"], "Meera", "approve", PED)
    with conn.cursor() as cur:
        cur.execute("UPDATE review_item SET extracted = extracted || '{\"output\": \"t cement\"}' "
                    "WHERE run_id = 'cem' AND extracted->>'quantity' = 'ghg_intensity_physical'")
    with pytest.raises(queue.ReviewError, match="vehicle makers and steel makers"):
        queue.to_template(conn, "Some Cement Ltd", "2025-26")


def test_offline_start_puts_recorded_runs_in_the_review_queue(conn, monkeypatch):
    """scripts/offline_start.load_review_queue: the demo's Review queue has values waiting after the first start."""
    import contextlib

    import db.connect
    from curation import queue
    from scripts import offline_start
    real = sorted((pipeline.ROOT / "curation" / "runs").glob("*-msil-integrated-report-2025-26-*.json"))
    pipeline.RUNS.mkdir(parents=True)
    for f in real:                                     # one model run and one rule-parser run of the same report
        (pipeline.RUNS / f.name).write_text(f.read_text())
    monkeypatch.setattr(db.connect, "connect", lambda: contextlib.nullcontext(conn))
    n = offline_start.load_review_queue()
    assert n > 0 and len(queue.queue(conn)) == n
    assert {i["run_id"] for i in queue.queue(conn)} == {real[-1].stem}             # the model run only
    assert offline_start.load_review_queue() == 0                                    # repeatable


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


# ---------------------------------------------------------------- assisted review (curation/assist.py)
def _item(i, q, per, val, checks, **extra):
    """A queue row as queue.queue() returns it, for the rules (no database)."""
    e = {"entity": "Acme Motors Ltd", "quantity": q, "period": per, "value": val, "unit": spec.QUANTITIES[q]["unit"],
         "value_canonical": float(val), "quoted_span": f"row {val}", "extractor": "gemini"}
    return {"id": i, "source_id": "s", "doc_sha256": "d" * 64, "page": "12", "table_ref": "BRSR P6 Q1",
            "extracted": e, "model_version": "fake-1", "checks": checks, "status": "pending", "run_id": "r",
            "hard_failed": bool(ck.hard_failures(checks)), "flagged": bool(ck.flags(checks))} | extra


def _checks(**failed):
    names = ("schema", "unit", "range", "verbatim_span", "value_in_span", "extractor_agreement", "triangulation")
    return [ck.r(n, n not in failed, failed.get(n, "")) for n in names]


def test_assist_suggests_scores_a_decision_and_says_why():
    import datetime as dt

    from curation import assist
    day = dt.date(2026, 12, 14)
    clean = assist.suggest(_item(1, "energy_total", "2025-26", 7738000, _checks()), today=day)
    assert clean["decision"] == "approve" and clean["note"].startswith("Assisted review")
    assert clean["pedigree"] == {"reliability": 1, "completeness": 2, "temporal": 1, "geographic": 1, "technological": 2}
    assert [s["key"] for s in clean["scores"]] == list(assist.PEDIGREE) and all(s["why"] for s in clean["scores"])
    assert "page 12" in clean["explanation"]["read"] and "7,738,000" in clean["explanation"]["read"]
    assert {c["result"] for c in clean["explanation"]["checks"]} == {"passed"}
    # one printed figure with nothing to confirm it: still approvable, reliability 2, and the note says so
    single = assist.suggest(_item(2, "scope1", "2025-26", 297556, _checks(
        triangulation="single source: no second document and no balance")), today=day)
    assert single["decision"] == "approve" and single["pedigree"]["reliability"] == 2
    assert "single source" in single["note"]
    # not on the page -> reject; unit in doubt -> another look; neither carries scores to approve with
    gone = assist.suggest(_item(3, "scope1", "2025-26", 1, _checks(verbatim_span="not on the cited page: 'x'")))
    unit = assist.suggest(_item(4, "scope1", "2025-26", 1, _checks(unit="unit 'kg' does not convert")))
    assert (gone["decision"], unit["decision"]) == ("reject", "re_extract")
    assert gone["pedigree"] is None and gone["note"] is None and gone["reasons"]
    twice = assist.suggest(_item(5, "scope1", "2025-26", 1, [*_checks(), ck.r(
        "balance", False, "not the balancing value: the report's scope1 that balances is 9 p.3")]))
    assert twice["decision"] == "reject" and "more than once" in twice["reasons"][0]
    norange = assist.suggest(_item(6, "ghg_intensity_physical", "2025-26", 1, _checks(
        range="no plausibility range for ghg_intensity_physical per 'mah' (A-N3-03): add one first")))
    assert norange["decision"] == "hold"
    # held for a person: the readings differ, the year before is far off, or the report gives two numbers
    differs = assist.suggest(_item(7, "scope1", "2025-26", 5, _checks(extractor_agreement="rule: 6 (differs)")))
    assert differs["decision"] == "hold" and differs["pedigree"] is None
    now, before = _item(8, "scope1", "2025-26", 900, _checks()), _item(9, "scope1", "2024-25", 100, _checks())
    assert assist.suggest(now, [now, before])["decision"] == "hold"
    assert assist.suggest(before, [now, before])["decision"] == "approve"
    a, b = _item(10, "scope2", "2025-26", 500, _checks()), _item(11, "scope2", "2025-26", 520, _checks())
    assert assist.suggest(a, [a, b])["decision"] == "hold" and "page 12" in assist.suggest(a, [a, b])["reasons"][0]
    assert assist.temporal_score("2015-16", day)[0] == 3 and assist.temporal_score("2005-06", day)[0] == 5
    assert assist.temporal_score(None, day)[0] == 3


def test_assist_change_from_the_assistant_is_limited_to_what_a_reviewer_may_change():
    from curation import assist
    ok = _item(1, "scope1", "2025-26", 5, _checks())
    assert assist.clean_change({"decision": "approve", "reliability": 1, "temporal": 9, "value": 7, "note": " x "},
                               ok) == {"decision": "approve", "pedigree": {"reliability": 1}, "note": "x"}
    bad = _item(2, "scope1", "2025-26", 5, _checks(unit="no"))
    assert assist.clean_change({"decision": "approve"}, bad) is None        # never approve over a failed check
    assert assist.clean_change({"decision": "delete everything"}, ok) is None and assist.clean_change("x", ok) is None


def _answer(verdict="reviewer_right", change=None, text="Yes: the balance confirms it."):
    def post(url, body, key):
        post.calls.append((url, body, key))
        return 200, {"modelVersion": "fake-2", "candidates": [{"content": {"parts": [{"text": json.dumps(
            {"answer": text, "verdict": verdict, "change": change})}]}}]}
    post.calls = []
    return post


def test_assisted_approval_and_questions(conn):
    from curation import assist, queue
    bad = json.loads(json.dumps(GOOD))
    bad["BRSR P6 Q7"][0]["value"] = 279556                         # scope 1 misread: fails its checks
    rec = _recorded(bad)
    queue.load(conn, rec)
    pipeline.RUNS.mkdir(parents=True)
    (pipeline.RUNS / "test-run.json").write_text(json.dumps(rec))
    plan = {s["id"]: s for s in assist.suggest_all(conn)}
    rows = {(i["extracted"]["quantity"], i["extracted"]["period"]): i for i in queue.queue(conn)}
    wrong, fine = rows[("scope1", "2025-26")], rows[("energy_total", "2024-25")]
    assert len(plan) == 10 and plan[wrong["id"]]["decision"] != "approve" and plan[fine["id"]]["decision"] == "approve"
    with pytest.raises(assist.AssistError):
        assist.approve(conn, [], "Meera")
    with pytest.raises(LookupError):
        assist.suggest_all(conn, [999999])
    out = assist.approve(conn, [wrong["id"], fine["id"]], "Meera")
    assert out["approved"] == [fine["id"]] and [h["id"] for h in out["held"]] == [wrong["id"]]
    got = queue.get(conn, fine["id"])
    assert got["status"] == "approved" and got["reviewer"] == "Meera" and got["pedigree"] == plan[fine["id"]]["pedigree"]
    assert queue.get(conn, wrong["id"])["status"] == "pending"
    with conn.cursor() as cur:
        cur.execute("SELECT after FROM audit_log WHERE action = 'n3_approved' AND object_id = %s", (str(fine["id"]),))
        assert cur.fetchone()[0]["assisted"] is True
    assert assist.approve(conn, [fine["id"]], "Meera") == {"approved": [], "held": [{"id": fine["id"],
                                                                                    "why": "already approved"}]}
    # one decision for chosen values, applied only where the rules suggest that same decision
    with pytest.raises(assist.AssistError):
        assist.decide_suggested(conn, [wrong["id"]], "Meera", "delete")
    other = rows[("scope2", "2024-25")]
    sug = plan[wrong["id"]]["decision"]
    assert sug in ("reject", "re_extract")
    sent = assist.decide_suggested(conn, [wrong["id"], other["id"]], "Meera", sug)
    assert sent["decided"] == [wrong["id"]] and sent["held"][0]["id"] == other["id"]
    assert sent["held"][0]["why"].startswith("suggested: Approve")
    back = queue.get(conn, wrong["id"])
    assert back["status"] == queue.STATUS[sug] and back["note"].startswith("Assisted review") and back["pedigree"] is None
    assert queue.get(conn, other["id"])["status"] == "pending"
    with conn.cursor() as cur:
        cur.execute("UPDATE review_item SET status = 'pending', reviewer = NULL, decided_at = NULL, note = NULL "
                    "WHERE id = %s", (wrong["id"],))                 # back in the queue for the questions below
    with pytest.raises(queue.ReviewError, match="person"):         # the rules never approve by themselves
        queue.decide(conn, rows[("scope2", "2025-26")]["id"], "n3", "approve", PED, assisted=True)

    # the question assistant: the value's record and page text go to the model, the reviewer's name does not
    with pytest.raises(assist.AssistUnavailable):
        assist.ask(conn, wrong["id"], "why?", "Meera", key="")
    post = _answer(change={"decision": "approve", "reliability": 3, "note": "see p.4"})
    a = assist.ask(conn, wrong["id"], "I think  this is right", "Meera Nair", post=post, key="k")
    sent = post.calls[0][1]["contents"][0]["parts"][0]["text"]
    assert "Total Scope 1 emissions tCO2e 297,556 250,608" in sent and "I think this is right" in sent
    assert "Meera" not in sent and post.calls[0][2] == "k"
    assert a["verdict"] == "reviewer_right" and a["change"] == {"pedigree": {"reliability": 3}, "note": "see p.4"}
    assert queue.get(conn, wrong["id"])["status"] == "pending"      # nothing is applied by an answer
    no = assist.ask(conn, wrong["id"], "again", "Meera", post=_answer("reviewer_wrong", {"reliability": 1}), key="k")
    assert no["change"] is None
    kept = assist.questions(conn, wrong["id"])
    assert [k["question"] for k in kept] == ["I think this is right", "again"] and kept[0]["change"] == a["change"]
    second = _answer("question_only")
    assist.ask(conn, wrong["id"], "third", "Meera", post=second, key="k")
    assert "Reviewer: again" in second.calls[0][1]["contents"][0]["parts"][0]["text"]     # earlier exchanges are sent
    with pytest.raises(assist.AssistError):
        assist.ask(conn, wrong["id"], " ", "Meera", post=post, key="k")
    with pytest.raises(assist.AssistError, match="words"):
        assist.ask(conn, wrong["id"], "w " * 401, "Meera", post=post, key="k")
    with pytest.raises(assist.AssistUnavailable):
        assist.ask(conn, wrong["id"], "q", "Meera", post=lambda *a: (429, {}), key="k")
    with pytest.raises(assist.AssistUnavailable):
        assist.ask(conn, wrong["id"], "q", "Meera", post=lambda *a: (200, {"candidates": []}), key="k")
    assert len(assist.questions(conn, wrong["id"])) == 3


def test_assisted_review_api(conn, monkeypatch):
    from fastapi.testclient import TestClient

    from api import main
    from api.routers import review
    from curation import assist, queue
    monkeypatch.setattr(review, "connect", lambda: psycopg.connect(os.environ["TEST_DATABASE_URL"], autocommit=True))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    queue.load(conn, _recorded())
    cl = TestClient(main.app)
    r = cl.post("/review/assist", json={}).json()
    assert r["assistant"] is False and len(r["items"]) == 10 and {i["decision"] for i in r["items"]} == {"approve"}
    one = r["items"][0]["id"]
    assert [i["id"] for i in cl.post("/review/assist", json={"ids": [one]}).json()["items"]] == [one]
    assert cl.post("/review/assist", json={"ids": ["x"]}).status_code == 422
    assert cl.post("/review/assist", json={"ids": [999999]}).status_code == 404
    assert cl.post("/review/assist/approve", json={"ids": []}).status_code == 422
    done = cl.post("/review/assist/approve", json={"ids": [one]})
    assert done.status_code == 200 and done.json() == {"approved": [one], "held": []}
    two = r["items"][1]["id"]
    assert cl.post("/review/assist/decide", json={"ids": [two], "decision": "bogus"}).status_code == 422
    held = cl.post("/review/assist/decide", json={"ids": [two], "decision": "reject"}).json()
    assert held["decided"] == [] and held["held"][0]["id"] == two          # the rules suggest approving it
    assert cl.post("/review/assist/decide", json={"ids": [two], "decision": "approve"}).json()["decided"] == [two]
    assert cl.get(f"/review/{one}/questions").json() == [] and cl.get("/review/999999/questions").status_code == 404
    assert cl.post(f"/review/{one}/ask", json={}).status_code == 422
    off = cl.post(f"/review/{one}/ask", json={"question": "why 2?"})
    assert off.status_code == 503 and off.json()["code"] == "assistant_unavailable"
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setattr(assist, "_post", _answer("question_only", text="Because nothing else confirms it."))
    ans = cl.post(f"/review/{one}/ask", json={"question": "why 2?"})
    assert ans.status_code == 200 and ans.json()["answer"].startswith("Because") and ans.json()["change"] is None
    assert cl.post("/review/assist", json={}).json()["assistant"] is True
    assert [q["question"] for q in cl.get(f"/review/{one}/questions").json()] == ["why 2?"]
