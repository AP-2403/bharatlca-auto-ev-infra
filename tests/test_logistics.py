"""Logistics stage (engine/logistics.py, A-L-01..06)."""
import numpy as np
import pytest

from engine import logistics as L

BOM = [{"component": "body", "mass_kg": 900.0}, {"component": "battery-pack", "mass_kg": 200.0}]


def test_constants_from_the_sources():
    assert L.MSIL_PER_VEHICLE == pytest.approx(225.4, abs=0.1)        # 522,056 t / (613,897 / 0.265)
    assert L.CARS_PER_TRIP == pytest.approx(7.06, abs=0.01)
    assert L.SEA_KG_TKM * 1000 == pytest.approx(2.02, abs=0.01)
    assert L.WTW == pytest.approx(1.225, abs=0.001)


def test_levels_and_parts():
    oem = L.distribution("msil", BOM, "domestic_2030")
    assert oem["level"] == 1 and set(oem["parts"]) == {"oem_disclosure"}
    bu = L.distribution(None, BOM, "imported_cells")
    assert bu["level"] == 4 and set(bu["parts"]) == {"inbound", "outbound", "import_shipping"}
    # inbound = 1.1 t x 400 km x 34.79 g/t-km x WTW
    assert bu["parts"]["inbound"][0] == pytest.approx(1.1 * 400 * 0.03479 * L.WTW)
    assert "import_shipping" not in L.distribution(None, BOM, "domestic_2030")["parts"]


def test_monte_carlo_is_reproducible_and_in_range():
    a = L.distribution(None, BOM, "imported_cells", n=500, seed=7)["total"]
    b = L.distribution(None, BOM, "imported_cells", n=500, seed=7)["total"]
    assert a.shape == (500,) and np.array_equal(a, b)
    lo = 1.1 * 100 * 0.03005 * L.WTW + 300 * L.HDV_KG_KM * L.WTW / L.CARS_PER_TRIP
    assert a.min() >= lo - 1e-9


def test_life_cycle_carries_the_stage():
    from engine.lifecycle import life_cycle
    assert "distribution" in life_cycle.__code__.co_varnames
