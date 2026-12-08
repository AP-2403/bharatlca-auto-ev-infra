"""Diesel fuel pathway (fuels/diesel.py, PDF Table 4 Energy 'Full'): ICCT (2021) Table A.18 India diesel, B0."""
import numpy as np
import pytest

from engine import scenario as scn
from engine.usephase import ice_use_ghg
from fuels import diesel
from fuels.e20 import pathways

VEH = {"id": "test-diesel", "powertrain": "diesel"}
SC = {"state": "IN-MH", "purchase_year": 2026}


def test_icct_table_a18():
    assert diesel.diesel_ci() == pytest.approx(95.0)              # WTW printed in Table A.18
    rows = pathways().query("pathway == 'diesel'")
    assert set(rows["source_id"]) == {"icct-global-lca-2021"} and len(rows) == 2


def test_use_phase_inputs():
    u = scn.use_inputs(VEH, SC)
    assert u.mj_per_l_or_kg == 36.0 and u.fuel.wtw_fossil == pytest.approx(0.095) and u.fuel.bio_energy_share == 0
    assert u.rho == scn.RHO["ICE"]
    f = scn.fuel_ci_fn(VEH, SC)
    assert f(pathways()) == pytest.approx(scn.diesel_pathway()[1])  # Monte Carlo function = deterministic fuel
    assert scn.use_gas_shares(VEH, SC) == {"land_use": 0.0, "biogenic": 0.0}


def test_use_phase_per_litre():
    """The ICE use phase on the diesel pathway: 36 MJ/L x 95 g CO2e/MJ = 3.42 kg CO2e per litre, well to wheel."""
    d_y = np.full(15, 10_000.0)
    u = scn.use_inputs(VEH, SC)
    mj_km = 4.5 / 100 * u.mj_per_l_or_kg
    kg = ice_use_ghg(d_y, mj_km, 1.0, u.fuel)
    assert kg == pytest.approx(150_000 * mj_km * 0.095)
    assert kg / 150_000 / (4.5 / 100) == pytest.approx(36 * 0.095)  # 3.42 kg CO2e per litre, well to wheel
