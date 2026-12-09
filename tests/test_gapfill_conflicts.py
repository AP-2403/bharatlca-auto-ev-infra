"""PDF §5 Integration: conflicting sources kept side by side (integration/conflicts.py) and the gap-filling order
(integration/gapfill.py), in the engine, the checks, the loader and the API."""
import copy
import math

import pytest

from engine.from_templates import system_from_templates
from engine.lca import Exchange, ModelError, Process, System
from integration import conflicts, gapfill
from integration.pedigree import Pedigree, sigma_ln
from integration.validate import check_process_payload

P1 = {"reliability": 1, "completeness": 1, "temporal": 1, "geographic": 1, "technological": 1}
P3 = {"reliability": 3, "completeness": 3, "temporal": 3, "geographic": 3, "technological": 3}


def _ex(**kw):
    return {"flow_id": "co2-fossil-air", "direction": "output", "amount": 2.0, "unit": "kg", "pedigree": P3,
            "provenance": {"source_id": "greet-2025-rev1"}} | kw


def test_best_quality_selected_and_spread_widens_sigma():
    ex = _ex(candidates=[{"amount": 1800, "unit": "g", "pedigree": P1, "provenance": {"source_id": "cea-co2-baseline-v22"}}])
    r = conflicts.resolve(ex)
    assert r["amount"] == 1800 and r["unit"] == "g" and r["pedigree"] == P1
    assert [c["selected"] for c in r["candidates"]] == [False, True]
    s = abs(math.log(2.0) - math.log(1.8)) / math.sqrt(2)          # sample sd of two logs
    assert r["spread_sigma"] == pytest.approx(s)
    assert conflicts.exchange_sigma(r) == pytest.approx(math.hypot(sigma_ln(Pedigree(**P1)), s))
    assert conflicts.resolve(_ex())["spread_sigma"] == 0.0


def test_tie_goes_to_lower_tier():
    ex = _ex(pedigree=P1, candidates=[{"amount": 3.0, "unit": "kg", "pedigree": P1,
                                       "provenance": {"source_id": "cea-co2-baseline-v22"}}])
    assert conflicts.resolve(ex)["amount"] == 3.0          # Tier 1 beats GREET (Tier 3) at equal pedigree


def test_sign_conflict_rejected():
    assert conflicts.check(_ex(candidates=[{"amount": -1, "unit": "kg", "pedigree": P1,
                                            "provenance": {"source_id": "greet-2025-rev1"}}]))


def _payload(level=1, state="IN", src_tier=1, candidates=None):
    ex = _ex(provenance={"source_id": "s"})
    if candidates:
        ex["candidates"] = candidates
    return {"template_version": "1.0", "submitter": "t",
            "sources": [{"id": "s", "title": "S", "publisher": "P", "tier": src_tier, "licence": "CC-BY-4.0"}],
            "flows": [{"id": "co2-fossil-air", "name": "CO2", "kind": "elementary", "unit": "kg"},
                      {"id": "widget", "name": "Widget", "kind": "technosphere", "unit": "kg"}],
            "processes": [{"id": "widget-x", "name": "W", "reference_flow_id": "widget", "reference_amount": 1,
                           "reference_unit": "kg", "state_code": state, "year": 2024, "gapfill_level": level,
                           "exchanges": [ex]}]}


def _failed(res, check):
    return [r for r in res if r["check"] == check and not r["passed"]]


def test_gapfill_check():
    assert not _failed(check_process_payload(_payload()), "gapfill")
    assert _failed(check_process_payload(_payload(src_tier=3)), "gapfill")           # proxy claims level 1
    proxy = _payload(level=4, src_tier=3)
    assert not _failed(check_process_payload(proxy), "gapfill")                       # pedigree P3: geographic 3
    proxy["processes"][0]["exchanges"][0]["pedigree"] = P1
    msg = _failed(check_process_payload(proxy), "gapfill")                            # A-INT-05: pedigree vs source
    assert msg and "geographic pedigree" in msg[0]["message"]
    proxy["processes"][0]["exchanges"][0]["pedigree"] = P1 | {"geographic": 3}
    assert not _failed(check_process_payload(proxy), "gapfill")
    proxy["processes"][0]["exchanges"][0]["pedigree"] = P1 | {"geographic": 2}
    assert _failed(check_process_payload(proxy), "gapfill")
    toy = _payload(level=1, src_tier=3)
    toy["processes"][0]["exchanges"][0]["pedigree"] = P1
    toy["processes"][0]["is_synthetic"] = True                                        # flagged test data: exempt
    assert not _failed(check_process_payload(toy), "gapfill")
    assert _failed(check_process_payload(_payload(state="RoW")), "gapfill")
    p = _payload(level=2)
    p["processes"][0]["exchanges"][0]["provenance"]["extractor"] = "n3-gemini"
    assert _failed(check_process_payload(p), "gapfill")
    p["processes"][0]["gapfill_level"] = 3
    assert not _failed(check_process_payload(p), "gapfill")
    p = _payload(level=5)
    assert _failed(check_process_payload(p), "gapfill")                               # level 5 must be flagged
    p["processes"][0]["ml_estimate"] = True
    assert not _failed(check_process_payload(p), "gapfill")


def test_conflict_check_in_payload():
    bad = _payload(candidates=[{"amount": 1, "unit": "kWh", "pedigree": P1, "provenance": {"source_id": "s"}}])
    assert _failed(check_process_payload(bad), "conflict")
    ok = _payload(candidates=[{"amount": 2.2, "unit": "kg", "pedigree": P1, "provenance": {"source_id": "s"}}])
    assert all(r["passed"] for r in check_process_payload(ok))


def _sys(providers):
    procs = [Process("car", "car", state_code="IN-MH", year=2025)] + providers
    exs = [Exchange(1, "car", "steel", "input", 1.0, "technosphere")]
    exs += [Exchange(10 + i, p.id, "co2", "output", float(i + 1), "elementary") for i, p in enumerate(providers)]
    return System(procs, exs, {"gwp": {"co2": 1.0}})


def test_provider_follows_gapfill_order():
    s = _sys([Process("steel-proxy", "steel", gapfill_level=4, state_code="RoW", year=2025),
              Process("steel-in-old", "steel", gapfill_level=2, state_code="IN", year=2019),
              Process("steel-in-mh", "steel", gapfill_level=2, state_code="IN-MH", year=2015),
              Process("steel-ml", "steel", gapfill_level=5, state_code="IN-MH", year=2025)])
    assert s.exchanges[0].provider_process_id == "steel-in-mh"      # level 2, same state wins over nearer year
    s = _sys([Process("a", "steel", gapfill_level=2, state_code="IN", year=2019),
              Process("b", "steel", gapfill_level=2, state_code="IN", year=2024)])
    assert s.exchanges[0].provider_process_id == "b"                # nearest year
    with pytest.raises(ModelError):                                 # an ML estimate alone is never picked
        _sys([Process("m1", "steel", gapfill_level=5), Process("m2", "steel", gapfill_level=5)])


def test_headline_guard():
    gapfill.headline_guard({"a": 4}, ["a"])
    with pytest.raises(gapfill.HeadlineError):
        gapfill.headline_guard({"a": 1, "m": 5}, ["a", "m"])


def test_engine_uses_selected_value():
    from validation import cs_a_production as csp
    t = copy.deepcopy(next(t for t in csp.templates() if any(p["id"] == "steel-crude-bf-bof-in-2023"
                                                             for p in t["processes"])))
    p = next(p for p in t["processes"] if p["id"] == "steel-crude-bf-bof-in-2023")
    ex = p["exchanges"][0]
    base = system_from_templates([t])
    b = base.solve({p["id"]: 1.0})
    ex["candidates"] = [{"amount": ex["amount"] * 1.5, "unit": ex["unit"], "pedigree": P1,
                         "provenance": {"source_id": "cea-co2-baseline-v22"}}]
    s = system_from_templates([t])
    r = s.solve({p["id"]: 1.0})
    cat = s.categories[0]
    assert r.score(cat) == pytest.approx(1.5 * b.score(cat), rel=1e-9)
    e0 = next(e for e in s.exchanges if e.process_id == p["id"])
    assert e0.sigma_ln > sigma_ln(Pedigree(**P1))
