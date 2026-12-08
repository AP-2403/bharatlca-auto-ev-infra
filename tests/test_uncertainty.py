"""Monte Carlo (PDF §4.4, engine/uncertainty.py): n = 1 equals the deterministic engine, the fuel linearisation equals
a direct recalculation, the vectorised break-even equals engine.usephase.breakeven_km, common random numbers, and
the PDF's "1,000 Monte Carlo runs finish in under 60 s"."""
import time

import numpy as np
import pytest

from engine import uncertainty as unc
from engine.usephase import breakeven_km
from ingestion.etl import greet

pytestmark = pytest.mark.skipif(not (greet.G1.exists() and greet.G2.exists()), reason="GREET workbooks absent")
SC = {"state": "IN-MH", "purchase_year": 2026}


@pytest.fixture(scope="module")
def svc():
    from api import service
    return service


def test_triangular():
    u = np.linspace(0, 1, 100_001)
    x = unc.triangular(u, 1.0, 1.24, 1.34)
    assert x.min() == pytest.approx(1.0) and x.max() == pytest.approx(1.34)
    assert x.mean() == pytest.approx((1.0 + 1.24 + 1.34) / 3, abs=1e-4)
    with pytest.raises(ValueError):
        unc.triangular(u, 1.0, 2.0, 1.5)


def test_breakeven_vectorised_equals_scalar():
    rng = np.random.default_rng(0)
    km = np.linspace(0, 150_000, 16)
    a = rng.normal(8000, 3000, (500, 1)) + np.cumsum(rng.normal(500, 400, (500, 16)), axis=1)
    b = rng.normal(5000, 3000, (500, 1)) + np.cumsum(rng.normal(700, 400, (500, 16)), axis=1)
    got = unc.breakeven_runs(km, a, b)
    for r in range(500):
        ref = breakeven_km(km, a[r], b[r])
        assert (np.isnan(got[r]) if ref is None else got[r] == pytest.approx(ref))
    assert np.isnan(got).any() and (~np.isnan(got)).any()


@pytest.mark.parametrize("vid", ["compact-tigor-bev", "compact-dzire-petrol", "compact-dzire-cng", "compact-city-ehev"])
def test_n1_equals_deterministic(svc, vid):
    from engine import scenario as scn
    from engine.lifecycle import PT_CLASS, life_cycle
    from engine.vehicle import production
    from validation import cs_a_production as csp
    system = svc._model()[0]
    v = svc._vehicle(vid)
    veh, bom = v["vehicle"], v["bom"]
    asm, _ = csp.assembly_process(veh["id"], system.p_index)
    s = scn.resolve(SC)
    u = scn.use_inputs(veh, s)
    repl = svc.greet_car.replacements(svc.GREET_PT[PT_CLASS[veh["powertrain"]]])
    from engine import eol
    e = eol.evaluate(system, eol.terms(system, veh, bom, s["eol_mode"], svc.eol_year(s)),
                     svc.unc.deterministic_intensities(system)[None, :])["net"][0]
    det = life_cycle(system, veh, bom, production(system, veh, bom, assembly_process=asm)["total"], u, repl,
                     assembly_process=asm, eol=float(e), refrigerant=eol.refrigerant_use(u.lifetime_years),
                     distribution=float(svc.logistics.distribution(
                         csp.OEM.get(vid), bom, s["cell_origin"] if veh["powertrain"] == "BEV" else "imported_cells")
                         ["total"][0]))
    mc = svc._run(vid, s, 1)["lc"]
    for k, x in det["stages"].items():
        assert mc["stages"][k][0] == pytest.approx(x, rel=1e-9, abs=1e-9), k
    assert mc["cumulative"][0] == pytest.approx(det["cumulative"], rel=1e-9)
    f = scn.fuel_ci_fn(veh, s)
    if f is not None:                    # the sampled function is the fuel the deterministic use phase runs on
        assert f(unc._pathways()) / 1000 == pytest.approx(
            (1 - u.fuel.bio_energy_share) * u.fuel.wtw_fossil + u.fuel.bio_energy_share * u.fuel.wtw_bio)


def test_fuel_linearisation_equals_direct(svc):
    from engine import scenario as scn
    df = unc._pathways()
    for vid in ("compact-dzire-petrol", "compact-dzire-cng"):
        f = scn.fuel_ci_fn(svc._vehicle(vid)["vehicle"], scn.resolve(SC))
        lin = unc.fuel_ci_samples(f, 50, 7)
        z = {(r.pathway, r.component): unc._rng(7, f"fuel:{r.pathway}:{r.component}").standard_normal(50)
             for r in df.itertuples()}
        for r in (0, 13, 49):
            d = df.copy()
            d["value_g_per_mj"] = [x.value_g_per_mj * np.exp(np.log(x.gsd) * z[(x.pathway, x.component)][r])
                                   for x in d.itertuples()]
            assert lin[r] == pytest.approx(f(d), rel=1e-9)


def test_monte_carlo_summary_and_common_random_numbers(svc):
    t = time.perf_counter()
    r = svc.assess("compact-tigor-bev", SC)                         # default: 1000 runs
    assert time.perf_counter() - t < 60                             # PDF Day-2 "done when"
    tot = r["total"]
    assert tot["n"] == 1000 and tot["p5"] < tot["median"] < tot["p95"]
    det = svc.assess("compact-tigor-bev", SC, uncertainty=False)["total"]["median"]
    assert tot["p5"] < det < tot["p95"] and tot["median"] == pytest.approx(det, rel=0.05)
    # the same vehicle twice: identical paired runs, P(A < B) = 0, never crosses
    c = svc.compare([{"label": "a", "vehicle_id": "compact-tigor-bev", "scenario": SC},
                     {"label": "b", "vehicle_id": "compact-tigor-bev", "scenario": SC}], ["planned"], n_runs=200)
    pw = c["pairwise"][0]
    assert pw["p_a_lower"] == 0.0 and pw["p_breakeven_within_lifetime"] == 0.0 and "breakeven_km" not in pw
    # same seed, same numbers; another seed, other numbers
    s1 = svc.assess("compact-dzire-petrol", SC, n_runs=200)["total"]
    assert svc.assess("compact-dzire-petrol", SC, n_runs=200)["total"] == s1
    assert svc.assess("compact-dzire-petrol", SC, n_runs=200, seed=1)["total"]["p95"] != s1["p95"]
    # a user-set rho is held fixed: the use-stage band narrows
    use = {x["stage"]: x["value"] for x in svc.assess("compact-tigor-bev", SC | {"real_world_factor": 1.34},
                                                     n_runs=200)["stages"]}["use_energy"]
    assert use["p5"] == pytest.approx(use["p95"])                   # the grid is a scenario, not sampled (A-U-17)


def test_grid_lc_processed_equals_recomputed():
    from engine import scenario as scn
    from ingestion.etl import greet_ethanol as ge
    if not ge.FACTORS.exists() or not ge.CEA_GUIDE.exists():
        pytest.skip("processed factors or CEA guide absent")
    f = ge.fuel_factors()
    assert scn.grid_lc() == pytest.approx(f["coal_in"] / f["coal_co2_in"], rel=1e-12)
