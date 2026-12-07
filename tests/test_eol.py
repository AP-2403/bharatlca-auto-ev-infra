"""N7 basic end of life (engine/eol.py, ingestion/etl/eol_n7.py): source spans, EPR trajectory, hand calculation of
each term, cut-off vs CFF, Monte Carlo wiring and the Sobol model."""
import numpy as np
import pytest

from engine import eol
from engine import uncertainty as unc
from ingestion.etl import greet, icct_eol

pytestmark = pytest.mark.skipif(not (greet.G2.exists() and icct_eol.PDF.exists()), reason="GREET / ICCT ID-424 absent")
SC = {"state": "IN-MH", "purchase_year": 2026, "functional_unit": "vehicle"}


@pytest.fixture(scope="module")
def svc():
    from api import service
    return service


@pytest.fixture(scope="module")
def system(svc):
    return svc._model()[0]


def test_sources():
    from ingestion.etl import eol_n7
    spans = eol_n7.check_icct()
    assert {"epr", "recyclability"} <= spans.keys()
    assert [eol_n7.epr_steel_target(y) for y in (2024, 2025, 2029, 2030, 2034, 2035, 2045)] == \
        [0.0, 0.08, 0.08, 0.13, 0.13, 0.18, 0.18]
    assert eol_n7.disposal_kwh() == pytest.approx(1.5339 * greet.KWH_PER_MMBTU, rel=1e-3)


def test_terms_by_hand(svc, system):
    from engine import battery
    from engine.scenario import GRID_BASE_YEAR
    from ingestion.etl import eol_n7
    v = svc._vehicle("compact-dzire-petrol")
    Q = unc.deterministic_intensities(system)[None, :]
    cut = eol.evaluate(system, eol.terms(system, v["vehicle"], v["bom"], "cutoff", 2041), Q)
    assert set(cut) == {"processing", "refrigerant", "net"}
    assert cut["processing"][0] == pytest.approx(0.18 * eol_n7.disposal_kwh() * battery.india_ef(GRID_BASE_YEAR))
    assert cut["refrigerant"][0] == pytest.approx(0.7 * 0.8 * (1 - 0.18 * 0.5) * 1530.0)      # A-N7-13
    cff = eol.evaluate(system, eol.terms(system, v["vehicle"], v["bom"], "cff", 2041), Q)
    m = lambda flows: sum(b["mass_kg"] for b in v["bom"] if b["material_flow_id"] in flows)
    q = lambda p: system.solve({p: 1.0}).score("gwp100")
    k = (1 - battery.CFF_A) * 0.95
    exp = k * (m(eol.STEEL_FLOWS) * (q(eol.P_STEEL_R) - q(eol.P_STEEL_V)) + m(eol.ALU_FLOWS) * (q(eol.P_AL_R) - q(eol.P_AL_V)))
    assert cff["metals"][0] == pytest.approx(exp) and exp < 0
    assert "battery" not in cff
    lo = eol.evaluate(system, eol.terms(system, v["vehicle"], v["bom"], "cff", 2041, informal_yield=0.5), Q)
    assert lo["metals"][0] > cff["metals"][0]                       # smaller informal yield, smaller credit
    with pytest.raises(ValueError):
        eol.terms(system, v["vehicle"], v["bom"], "landfill", 2041)


def test_bev_battery_term(svc, system):
    from engine import battery
    v = svc._vehicle("compact-tigor-bev")
    Q = unc.deterministic_intensities(system)[None, :]
    t = eol.evaluate(system, eol.terms(system, v["vehicle"], v["bom"], "cff", 2041), Q)
    per_kwh = battery.eol_per_kwh(system, "LFP", "recycling", Q)["net"][0]
    assert t["battery"][0] == pytest.approx(0.70 * v["vehicle"]["battery_kwh"] * per_kwh)       # BWMR collection


def test_bwmr():
    from ingestion.etl import eol_n7
    spans = eol_n7.check_bwmr()
    assert spans["collection"]["source_id"] == "moefcc-bwmr-2022"
    assert spans["row_xi_80_to_70"]["source_id"] == "moefcc-bwmr-amend-2023"           # A-N7-07
    assert spans["recycled_content_2024"]["source_id"] == "moefcc-bwmr-amend-2024-2"
    assert eol_n7.ev_battery_collection(2041) == 0.70 and eol_n7.ev_battery_collection(2028) == 0.0
    assert [eol_n7.ev_recovery_target(y) for y in (2024, 2025, 2026, 2035)] == [0.70, 0.80, 0.90, 0.90]
    assert [eol_n7.ev_recycled_content(y) for y in (2026, 2027, 2030, 2040)] == [0.0, 0.05, 0.20, 0.20]


def test_eol_year_moves_formal_share(svc):
    st = lambda r: next(s["value"]["median"] for s in r["stages"] if s["stage"] == "end_of_life")
    long = svc.assess("compact-dzire-petrol", SC, uncertainty=False)
    short = svc.assess("compact-dzire-petrol", SC | {"lifetime_years": 5}, uncertainty=False)   # EoL 2031: 13 %
    proc = lambda r, f: st(r) - eol.refrigerant_eol(f)                # processing scales with the formal share
    assert proc(short, 0.13) == pytest.approx(proc(long, 0.18) * 0.13 / 0.18)
    assert st(short) > st(long)                                       # less formal recovery: more A/C gas vented


def test_mc_and_modes(svc):
    cut = svc.assess("compact-tigor-bev", SC, n_runs=300)
    cff = svc.assess("compact-tigor-bev", SC | {"eol_mode": "cff"}, n_runs=300)
    e = lambda r: next(s["value"] for s in r["stages"] if s["stage"] == "end_of_life")
    assert e(cut)["p5"] == pytest.approx(e(cut)["p95"])            # cut-off: grid constant, not sampled
    assert e(cff)["p95"] < 0 and e(cff)["p5"] < e(cff)["p95"]      # credit, sampled through the metal LCIs
    assert cff["total"]["median"] < cut["total"]["median"]
    assert all(link["value"] > 0 for link in cff["sankey"]["links"] if link["target"] == "total")


def test_sobol_model_includes_eol():
    from api import service
    from engine import scenario as scn
    from engine.sensitivity import BASE, CaseModel
    m = CaseModel(BASE | {"eol_mode": "cff"})
    from engine.lifecycle import RHO_RANGE
    j = [p.name for p in m.params].index("use:rho")
    for i, c in enumerate(m.cars):
        u = np.full((1, len(m.params)), 0.5)
        lo, hi = RHO_RANGE[c.cls]
        u[0, j] = (c.rho0 - lo) / (hi - lo)
        lc = service._run(c.id, scn.resolve(BASE | {"eol_mode": "cff"}), 1)["lc"]
        assert m.evaluate(u)[0, i] == pytest.approx(float(lc["total"][0]), rel=1e-9), c.id


def test_ipcc_mac():
    from ingestion.etl import ipcc_mac
    if not ipcc_mac.PDF.exists():
        pytest.skip("IPCC 2006 V3 Ch7 absent")
    assert set(ipcc_mac.check()) == set(ipcc_mac.SPANS) | set(ipcc_mac.RVSF_SPANS)
    assert ipcc_mac.use_kg(15) == pytest.approx(0.7 * (0.005 + 0.20 * 15))
    assert ipcc_mac.eol_kg(0.0) == pytest.approx(0.56) and ipcc_mac.eol_kg(1.0) == pytest.approx(0.28)
    assert eol.refrigerant_use(10) < eol.refrigerant_use(15)


def test_refrigerant_in_maintenance(svc):
    s = {**SC, "lifetime_years": 15}
    a = svc._run("compact-dzire-petrol", svc.scn.resolve(s), 1)["lc"]["stages"]
    assert a["maintenance"][0] > eol.refrigerant_use(15)
