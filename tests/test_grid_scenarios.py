"""N1 future grid scenarios."""
import numpy as np
import pandas as pd
import pytest

from grid import scenarios as sc

YEARS = range(2025, 2046)


def nat_fixture():
    # straight historical line 0.750 (2017) -> 0.675 (2025)
    ys = np.arange(2017, 2026)
    return pd.DataFrame({"year": ys, "ef_official": 0.750 - (0.075 / 8) * (ys - 2017)})


def test_nep_and_ogm_agree():
    assert sc.NEP_2026 + 3 * sc.NEP_SLOPE == pytest.approx(sc.OGM_2029, abs=1e-3)


def test_trajectories_start_at_actual_and_are_ordered():
    nat = nat_fixture()
    slow = sc.historical_slope(nat)
    assert slow == pytest.approx(-0.075 / 8)
    t = {s: sc.national_trajectory(s, YEARS, 0.675, slow) for s in sc.SCENARIOS}
    for s in sc.SCENARIOS:
        assert t[s][2025] == pytest.approx(0.675)
        assert (np.diff(t[s].values) <= 1e-12).all()             # never increasing
        assert (t[s] >= sc.FLOOR).all()
    for y in range(2026, 2046):
        assert t["slow"][y] >= t["planned"][y] >= t["accelerated"][y] - 1e-12
    assert t["accelerated"][2031] == pytest.approx(sc.NEP_2031)  # NEP target met on schedule
    assert t["planned"][2026] == pytest.approx(0.675 + sc.NEP_SLOPE)


def test_unknown_scenario():
    with pytest.raises(ValueError):
        sc.national_trajectory("magic", YEARS, 0.675, -0.01)


def test_state_scaling_is_multiplicative():
    from grid.state_factors import GridResult
    states = pd.DataFrame({"state_code": ["IN-HP", "IN-BR"], "fy": "2025-26", "year": 2025,
                           "scenario": "historical", "ef_production": [0.0, 1.0], "ef_consumption": [0.0, 1.0],
                           "td_loss": [0.15, 0.2], "td_loss_fy": "2023-24", "is_synthetic": False,
                           "area": ["IN-HP", "IN-BR"]})
    res = GridResult("2025-26", pd.DataFrame(), states, 0.7, 1.03, 0.676, 0.675)
    nat = nat_fixture()
    t = sc.build_table(YEARS, res=res, national=nat)
    p = t[t["scenario"] == "planned"].set_index(["state_code", "year"])["ef_consumption"]
    assert p[("IN-HP", 2035)] == 0.0                              # hydro state stays zero
    assert p[("IN-BR", 2035)] == pytest.approx(sc.national_trajectory("planned", [2035], 0.675,
                                                sc.historical_slope(nat))[2035] / 0.675)
    assert set(t["scenario"]) == {"historical", *sc.SCENARIOS}
