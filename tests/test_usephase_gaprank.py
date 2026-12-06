import numpy as np
import pytest

from engine.gaprank import GapInput, priority, rank
from engine.usephase import FuelPathway, annual_km, bev_use_ghg, breakeven_km, cumulative_curve, ice_use_ghg

FLAT = np.full(24, 1 / 24)


def test_annual_km_uniform():
    d = annual_km(150_000, 15)
    assert d.shape == (15,) and d.sum() == pytest.approx(150_000) and d[0] == pytest.approx(10_000)


def test_eq1_flat_profile_hand_calc():
    # 150,000 km * 0.15 kWh/km * rho 1.2 * EF 0.7 / (1 - 0.2) = 23,625 kg
    L = 15
    g = bev_use_ghg(annual_km(150_000, L), 0.15, 1.2, FLAT,
                    np.full(L, 0.7), np.ones((L, 24)), np.full(L, 0.2))
    assert g == pytest.approx(150_000 * 0.15 * 1.2 * 0.7 / 0.8)


def test_eq1_time_of_day_and_trajectory():
    L = 2
    w = np.zeros(24); w[2] = 1.0                       # all charging at 02:00
    pi = np.ones((L, 24)); pi[:, 2] = 1.1              # night grid 10% dirtier
    g = bev_use_ghg(np.array([10_000, 10_000]), 0.1, 1.0, w, np.array([0.8, 0.6]), pi, np.array([0.0, 0.0]))
    assert g == pytest.approx(10_000 * 0.1 * 1.1 * (0.8 + 0.6))


def test_eq1_eta_ch_default_is_wall_socket():
    L = 1
    args = (np.array([1000.0]), 0.2, 1.0, FLAT, np.array([1.0]), np.ones((L, 24)), np.array([0.0]))
    assert bev_use_ghg(*args) == pytest.approx(200.0)
    assert bev_use_ghg(*args, eta_ch=0.9) == pytest.approx(200.0 / 0.9)


def test_eq1_rejects_bad_profile():
    with pytest.raises(ValueError):
        bev_use_ghg(np.array([1.0]), 0.1, 1.0, np.ones(24), np.array([0.7]), np.ones((1, 24)), np.array([0.1]))


def test_ice_equation():
    fuel = FuelPathway(wtw_fossil=0.09, wtw_bio=0.05, bio_energy_share=0.14, tailpipe_non_co2=0.002)
    g = ice_use_ghg(annual_km(100_000, 10), 2.0, 1.1, fuel)
    assert g == pytest.approx(100_000 * (2.0 * 1.1 * (0.86 * 0.09 + 0.14 * 0.05) + 0.002))


def test_breakeven():
    d = np.full(10, 10_000.0)
    km, bev = cumulative_curve(10_000, d, np.full(10, 1_000.0))
    _, ice = cumulative_curve(6_000, d, np.full(10, 2_000.0))
    # 10,000 + 0.1x = 6,000 + 0.2x  -> x = 40,000 km
    assert breakeven_km(km, bev, ice) == pytest.approx(40_000)
    assert breakeven_km(km, ice, bev) is None


def test_eq2_priority_and_rank():
    assert priority(0.4, 5.0, 1) == pytest.approx(0.4)
    assert priority(0.4, 1.0, 1) == 0.0                 # best data is never a collection priority
    assert priority(0.4, 3.0, 2) == pytest.approx(0.1)
    out = rank([GapInput("grid", 0.5, 2.0, 1), GapInput("cells", 0.3, 4.0, 2), GapInput("tyres", 0.01, 5.0, 1)])
    assert [g["parameter"] for g in out] == ["grid", "cells", "tyres"]
    assert out[0]["rank"] == 1
