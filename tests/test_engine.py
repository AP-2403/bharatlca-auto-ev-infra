"""Engine vs hand calculation (PDF §6.1 Week 2 check: 'the engine matches a hand-calculated test system')."""
import numpy as np
import pytest

from engine.lca import Exchange, ModelError, Process, System, summarise

CH4 = 29.8  # IPCC AR6 GWP100, fossil methane


def toy_system(sigma=0.0) -> System:
    procs = [
        Process("elec", "electricity"),
        Process("steel", "steel"),
        Process("biw", "body"),
    ]
    ex = [
        Exchange(1, "elec", "co2", "output", 0.8, "elementary", sigma_ln=sigma),
        Exchange(2, "steel", "electricity", "input", 0.5, "technosphere", sigma_ln=sigma),
        Exchange(3, "steel", "co2", "output", 2.0, "elementary", sigma_ln=sigma),
        Exchange(4, "steel", "ch4", "output", 0.001, "elementary", sigma_ln=sigma),
        Exchange(5, "biw", "steel", "input", 300.0, "technosphere", sigma_ln=sigma),
        Exchange(6, "biw", "electricity", "input", 100.0, "technosphere", sigma_ln=sigma),
    ]
    return System(procs, ex, {"gwp100": {"co2": 1.0, "ch4": CH4}})


def test_hand_calculation():
    # CO2 = 300*2 + (300*0.5 + 100)*0.8 = 800 kg ; CH4 = 0.3 kg
    r = toy_system().solve({"biw": 1})
    assert r.score("gwp100") == pytest.approx(800 + 0.3 * CH4)
    np.testing.assert_allclose(r.supply, [250.0, 300.0, 1.0])


def test_hotspots_sum_to_total():
    r = toy_system().solve({"biw": 1})
    assert sum(v for _, v in r.hotspots("gwp100")) == pytest.approx(r.score("gwp100"))
    assert r.hotspots("gwp100")[0][0] == "steel"


def test_reference_amount_scaling():
    s = toy_system()
    s.processes[1].reference_amount = 1000.0  # steel process expressed per tonne
    for e in s.exchanges:
        if e.process_id == "steel":
            e.amount *= 1000
    assert s.solve({"biw": 1}).score("gwp100") == pytest.approx(800 + 0.3 * CH4)


def test_ambiguous_provider_rejected():
    procs = [Process("e1", "electricity"), Process("e2", "electricity"), Process("x", "x")]
    ex = [Exchange(1, "x", "electricity", "input", 1.0, "technosphere")]
    with pytest.raises(ModelError):
        System(procs, ex, {})


def test_monte_carlo_zero_sigma_is_deterministic():
    s = toy_system(0.0)
    mc = s.monte_carlo({"biw": 1}, "gwp100", n=20)
    assert np.allclose(mc, 800 + 0.3 * CH4)


def test_monte_carlo_common_random_numbers():
    # Same seed, same exchange ids -> identical draws, so differences between alternatives
    # come only from what differs between them (PDF §4.4).
    a = toy_system(0.1).monte_carlo({"biw": 1}, "gwp100", n=200, seed=7)
    b = toy_system(0.1).monte_carlo({"biw": 1}, "gwp100", n=200, seed=7)
    c = toy_system(0.1).monte_carlo({"biw": 1}, "gwp100", n=200, seed=8)
    assert np.array_equal(a, b)
    assert not np.array_equal(a, c)
    d = summarise(a, "kg CO2e")
    assert d["p5"] < d["median"] < d["p95"]
    assert d["median"] == pytest.approx(808.94, rel=0.05)
