"""api/service.py: one comparison for /compare and /insights with the same body (A-DEP-11), and the shared engine
values built once under concurrency (engine/memo.py)."""
import time
from concurrent.futures import ThreadPoolExecutor

from api import service
from engine import uncertainty as unc

ALTS = [{"label": "A", "vehicle_id": "x", "scenario": {"state": "IN-MH", "purchase_year": 2026}},
        {"label": "B", "vehicle_id": "y", "scenario": {"state": "IN-MH", "purchase_year": 2026}}]


def _counting(monkeypatch, delay=0.0):
    calls = []

    def fake(alternatives, grid_scenarios=None, n_runs=1000, seed=42, uncertainty=True):
        calls.append((alternatives[0]["label"], n_runs))
        time.sleep(delay)
        return {"results": [{"label": a["label"]} for a in alternatives], "pairwise": [], "cumulative_curves": []}
    monkeypatch.setattr(service, "compare_now", fake)
    service._compare_recent.cache_clear()
    return calls


def test_same_body_together_or_soon_after_is_computed_once(monkeypatch):
    monkeypatch.setenv("BHARATLCA_RESULT_REUSE_S", "60")
    calls = _counting(monkeypatch, delay=0.2)
    with ThreadPoolExecutor(4) as ex:
        got = list(ex.map(lambda _: service.compare(ALTS, None, 1000, 42), range(4)))
    assert len(calls) == 1
    got[0]["results"].clear()                                    # every caller has its own copy
    assert service.compare(ALTS, None, 1000, 42)["results"] == [{"label": "A"}, {"label": "B"}]
    assert len(calls) == 1                                       # soon after: reused
    service.compare(ALTS, None, 500, 42)                         # another body: computed
    assert len(calls) == 2
    service._compare_recent.cache_clear()


def test_insights_reuse_the_comparison(monkeypatch):
    import insights.rules
    monkeypatch.setenv("BHARATLCA_RESULT_REUSE_S", "60")
    calls = _counting(monkeypatch)
    monkeypatch.setattr(service, "_vehicle", lambda vid: {"vehicle": {"powertrain": "BEV"}})
    monkeypatch.setattr(insights.rules, "generate", lambda result, alts, pts: [{"n": len(result["results"])}])
    service.compare(ALTS)
    assert service.insights(ALTS) == [{"n": 2}]
    assert len(calls) == 1
    service._compare_recent.cache_clear()


def test_no_reuse_when_switched_off(monkeypatch):
    monkeypatch.setenv("BHARATLCA_RESULT_REUSE_S", "0")
    calls = _counting(monkeypatch)
    service.compare(ALTS)
    service.compare(ALTS)
    assert len(calls) == 2


def test_sampled_intensities_are_built_once_and_bounded(monkeypatch):
    system = service._model()[0]
    unc._intensities.cache_clear()
    n_draws = []
    real = system._draws

    def counting(*a, **k):
        n_draws.append(1)
        return real(*a, **k)
    monkeypatch.setattr(system, "_draws", counting)
    with ThreadPoolExecutor(4) as ex:
        got = list(ex.map(lambda _: unc.intensities(system, "gwp100", 20, 7), range(4)))
    assert len(n_draws) == 2                                     # one build: technosphere and biosphere draws
    assert all(g is got[0] for g in got) and not got[0].flags.writeable
    for seed in range(unc.Q_CACHE + 2):
        unc.intensities(system, "gwp100", 5, seed)
    assert unc._intensities.cache_info().currsize == unc.Q_CACHE
    unc._intensities.cache_clear()


def test_release_memory_is_safe_everywhere():
    service.release_memory()
    service.release_memory()


def test_a_mistyped_reuse_setting_never_fails_a_comparison(monkeypatch):
    # B-06: an operator's typo falls back to the default with a warning; the visitor's request still works
    monkeypatch.setenv("BHARATLCA_RESULT_REUSE_S", "2m")
    calls = _counting(monkeypatch)
    assert service.compare(ALTS)["results"] == [{"label": "A"}, {"label": "B"}]
    assert len(calls) == 1
    service._compare_recent.cache_clear()


def test_a_damaged_gap_ranking_is_not_ready_not_invalid_input(monkeypatch, tmp_path):
    import pytest
    for text in ("{not json", '{"case_study": "CS-A"}'):
        f = tmp_path / "gaps_CS-A.json"
        f.write_text(text)
        monkeypatch.setattr(service, "gaps_file", lambda _c, f=f: f)
        service._gaps_read.cache_clear()
        with pytest.raises(service.NotReady):
            service.gaps("CS-A", 3)
    service._gaps_read.cache_clear()
