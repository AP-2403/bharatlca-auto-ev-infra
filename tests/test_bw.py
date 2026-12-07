"""engine/bw.py: bw2calc (Brightway 2.5) gives the engine's results (PDF §6), deterministic and in distribution."""
import numpy as np
import pytest

pytest.importorskip("bw2calc")

from engine import bw
from engine.lca import Exchange, Process, System


def _toy():
    procs = [Process("car", "car"), Process("steel", "steel"), Process("power", "kwh", reference_amount=2.0)]
    exs = [Exchange(1, "car", "steel", "input", 800.0, "technosphere", sigma_ln=0.1),
           Exchange(2, "car", "kwh", "input", 500.0, "technosphere", sigma_ln=0.2),
           Exchange(3, "steel", "kwh", "input", 0.6, "technosphere", sigma_ln=0.1),
           Exchange(4, "steel", "co2", "output", 1.8, "elementary", sigma_ln=0.15),
           Exchange(5, "power", "co2", "output", 1.4, "elementary", sigma_ln=0.1),
           Exchange(6, "power", "ch4", "output", 0.002, "elementary", sigma_ln=0.5),
           Exchange(7, "steel", "co2", "output", -0.1, "elementary", sigma_ln=0.0)]   # negative + duplicate
    return System(procs, exs, {"gwp100": {"co2": 1.0, "ch4": 27.0}})


def test_toy_deterministic():
    s = _toy()
    assert bw.score(s, {"car": 1.0}, "gwp100") == pytest.approx(s.solve({"car": 1.0}).score("gwp100"), rel=1e-12)


def test_toy_monte_carlo_same_distribution():
    s = _toy()
    a = s.monte_carlo({"car": 1.0}, "gwp100", n=4000, seed=1)
    b = bw.monte_carlo(s, {"car": 1.0}, "gwp100", n=4000, seed=2)
    for q in (5, 50, 95):
        assert np.percentile(b, q) == pytest.approx(np.percentile(a, q), rel=0.03), q


def test_cs_a_vehicles():
    from ingestion.etl import greet
    if not greet.G2.exists():
        pytest.skip("GREET absent")
    rows = bw.cs_a_check()
    assert len(rows) == 4 and all(r["rel_diff"] < 1e-9 for r in rows)
