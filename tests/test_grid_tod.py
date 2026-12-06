"""N1 time-of-day profile pi_h and charging profiles w_h."""
import numpy as np
import pandas as pd
import pytest

from grid import tod_profiles as tod
from ingestion.etl import cea_baseline, grid_india_psp

EF = {"THERMAL": 1.0, "GAS": 0.5}


def synthetic_day(day="2026-01-14"):
    slot = np.arange(96)
    hour = slot // 4
    solar = np.where((hour >= 7) & (hour < 18), 60_000 * np.sin(np.pi * (slot - 28) / 44).clip(0), 0.0)
    df = pd.DataFrame({"NUCLEAR": 6_000.0, "WIND": 10_000.0, "SOLAR": solar, "HYDRO": 15_000.0,
                       "GAS": 3_000.0, "THERMAL": 150_000.0 - 0.8 * solar, "STORAGE": 0.0, "OTHERS": 2_000.0})
    df.insert(0, "slot", slot)
    df.insert(0, "hour", hour)
    df.insert(0, "day", day)
    return df


def test_charging_profiles_sum_to_one():
    w = tod.charging_profiles()
    s = w.groupby("profile")["w"].sum()
    assert set(s.index) == {"home_night", "workplace_solar_noon", "depot"}
    assert np.allclose(s.values, 1.0)
    assert (w["w"] >= 0).all()


def test_pi_is_generation_weighted_unity_and_noon_is_clean():
    ts = pd.concat([synthetic_day("2026-01-14"), synthetic_day("2026-07-14")], ignore_index=True)
    pi = tod.pi_profile(ts, EF)
    assert len(pi) == 24
    assert (pi["pi"] * pi["gen_mwh_mean"]).sum() / pi["gen_mwh_mean"].sum() == pytest.approx(1.0)
    p = pi.set_index("hour")["pi"]
    assert p[12] < 1.0 < p[2]
    w = tod.charging_profiles()
    assert tod.profile_factor(pi, w, "workplace_solar_noon") < 1.0 < tod.profile_factor(pi, w, "home_night")


def test_flat_grid_gives_flat_pi():
    ts = synthetic_day()
    ts["SOLAR"] = 0.0
    ts["THERMAL"] = 150_000.0
    pi = tod.pi_profile(ts, EF)
    assert np.allclose(pi["pi"], 1.0)


RAW_FILES = sorted(grid_india_psp.RAW.glob("*.xls")) if grid_india_psp.RAW.exists() else []


@pytest.mark.skipif(len(RAW_FILES) < 4 or not cea_baseline.RAW.exists(), reason="Grid-India/CEA raw files absent")
def test_real_profile():
    ts = grid_india_psp.read_all()
    assert sorted(ts["day"].unique()) == ["2026-01-14", "2026-04-14", "2026-07-14", "2026-10-14"]
    assert (ts.groupby("day").size() == 96).all()
    assert (ts[grid_india_psp.SOURCES] >= 0).all().all()
    ef = tod.fuel_factors(cea_baseline.read_stations())
    assert 0.9 < ef["THERMAL"] < 1.1 and 0.35 < ef["GAS"] < 0.6
    pi = tod.pi_profile(ts, ef).set_index("hour")["pi"]
    assert pi.idxmin() in range(10, 15) and pi[12] < 0.85 and pi[3] > 1.05
    w = tod.charging_profiles()
    pi_df = pi.reset_index()
    assert tod.profile_factor(pi_df, w, "workplace_solar_noon") == pytest.approx(0.79, abs=0.03)
    assert tod.profile_factor(pi_df, w, "home_night") == pytest.approx(1.13, abs=0.03)
