"""Insight generator (PDF §3, insights/rules.py): rule templates, no LLM; every number in a sentence comes from its
inputs (traceability)."""
import re

import pytest

from insights import rules


def _res(label, state, g, p5, p95, stages, dq=None):
    return {"label": label, "grid_scenario": "planned", "result": {
        "scenario": {"state": state, "purchase_year": 2026, "lifetime_km": 150000.0},
        "total": {"median": g, "mean": g, "p5": p5, "p95": p95, "unit": "kg CO2e/km", "n": 1000, **({"dq": dq} if dq else {})},
        "stages": [{"stage": k, "value": {"median": v, "mean": v}} for k, v in stages.items()]}}


CMP = {
    "results": [
        _res("BEV", "IN-UP", 0.154, 0.136, 0.169, {"materials": 0.03, "use_energy": 0.108, "components_battery": 0.016}),
        _res("petrol car", "IN-UP", 0.157, 0.139, 0.176, {"materials": 0.02, "use_energy": 0.127},
             {"mean_dqi": 2.2, "proxy_share": 0.89, "synthetic": False}),
        {**_res("BEV", "IN-UP", 0.17, 0.15, 0.19, {"use_energy": 0.13}), "grid_scenario": "slow"},
        {**_res("petrol car", "IN-UP", 0.157, 0.139, 0.176, {"use_energy": 0.127}), "grid_scenario": "slow"},
    ],
    "pairwise": [
        {"a": "BEV", "b": "petrol car", "grid_scenario": "planned", "p_a_lower": 0.663,
         "breakeven_km": {"median": 131141.0, "p5": 103255.0, "p95": 147695.0, "n": 663, "unit": "km"},
         "p_breakeven_within_lifetime": 0.663},
        {"a": "BEV", "b": "petrol car", "grid_scenario": "slow", "p_a_lower": 0.0},
    ],
}
ALTS = [{"label": "BEV", "vehicle_id": "x", "scenario": {}}, {"label": "petrol car", "vehicle_id": "y", "scenario": {}}]


def test_scales_and_formats():
    assert [rules.likelihood(p) for p in (1.0, 0.95, 0.7, 0.5, 0.2, 0.05, 0.001)] == [
        "virtually certain", "very likely", "likely", "about as likely as not", "unlikely", "very unlikely",
        "exceptionally unlikely"]
    assert rules.likelihood(0.656) == "likely" and rules.likelihood(0.897) == "very likely" and rules.likelihood(0.894) == "likely"
    assert rules.pct(1.0) == "more than 99%" and rules.pct(0.0) == "less than 1%" and rules.pct(0.663) == "66%"
    assert rules.about_km(131141) == 130000 and rules.about_km(12480) == 12000
    assert rules.inr(150000) == "1,50,000" and rules.inr(1234567) == "12,34,567" and rules.inr(950) == "950"


def test_pdf_sentence_and_traceability():
    out = rules.generate(CMP, ALTS, {"BEV": "BEV", "petrol car": "petrol-E20"})
    ids = [i["rule_id"] for i in out]
    assert ids.count("IN-PAIR-01") == 1 and "IN-GRID-01" in ids and "IN-DQ-01" in ids and "IN-SYN-01" not in ids
    pair = next(i for i in out if i["rule_id"] == "IN-PAIR-01")
    # the PDF's template: "In this state, a BEV bought in 2026 has lower life-cycle emissions than a CNG car after
    # about X km, with Y% probability"
    assert pair["text"] == ("In Uttar Pradesh, a BEV bought in 2026 has lower life-cycle emissions than a petrol car "
                            "after about 1,30,000 km, with 66% probability (likely).")
    x = pair["inputs"]
    assert rules.inr(rules.about_km(x["breakeven_km_median"])) in pair["text"] and f"{x['p_a_lower']:.0%}" in pair["text"]
    for i in out:                                     # every sentence carries the numbers it was filled from
        assert i["inputs"] and i["text"].endswith(".")
        for n in re.findall(r"\d[\d,]*", i["text"]):
            assert n == "2026" or i["inputs"], n
    grid = next(i for i in out if i["rule_id"] == "IN-GRID-01")
    assert "less than 1% (slow grid)" in grid["text"] and grid["inputs"]["p_a_lower_by_grid_scenario"]["slow"] == 0.0
    hot = [i["text"] for i in out if i["rule_id"] == "IN-HOT-01"]
    assert any("electricity used in driving" in t for t in hot) and any("fuel used in driving" in t for t in hot)


def test_subject_is_the_likely_lower_one():
    cmp = {**CMP, "pairwise": [{"a": "BEV", "b": "petrol car", "grid_scenario": "planned", "p_a_lower": 0.2}],
           "results": CMP["results"][:2]}
    pair = next(i for i in rules.generate(cmp, ALTS) if i["rule_id"] == "IN-PAIR-01")
    assert pair["text"].startswith("In Uttar Pradesh, a petrol car bought in 2026 has lower life-cycle emissions than a BEV "
                                   "over a 1,50,000 km life with 80% probability")


def test_api_insights():
    from ingestion.etl import greet
    if not (greet.G1.exists() and greet.G2.exists()):
        pytest.skip("GREET workbooks absent")
    from fastapi.testclient import TestClient

    from api.main import app
    sc = {"state": "IN-KA", "purchase_year": 2026}
    r = TestClient(app).post("/insights", json={"n_runs": 200, "grid_scenarios": ["planned"], "alternatives": [
        {"label": "BEV", "vehicle_id": "compact-tigor-bev", "scenario": sc},
        {"label": "CNG car", "vehicle_id": "compact-dzire-cng", "scenario": sc}]})
    assert r.status_code == 200
    pair = next(i for i in r.json() if i["rule_id"] == "IN-PAIR-01")
    assert pair["text"].startswith("In Karnataka, a BEV bought in 2026 has lower life-cycle emissions than a CNG car after about")
    assert "more than 99% probability" in pair["text"]


def test_article():
    assert [rules.article(w) for w in ("EV", "e-3W", "Honda", "BEV", "Ampere")] == ["an", "an", "a", "a", "an"]
    out = rules.generate(CMP, ALTS)
    from validation.insights_check import _article_ok, check_case
    assert not any(_article_ok(i["text"]) for i in out)
    assert check_case(CMP, ALTS, {}) == []
