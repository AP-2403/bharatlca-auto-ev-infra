"""N5 spend-based input-output closure (engine/io_closure.py, ingestion/etl/exiobase.py): the power series equals the
Leontief inverse, covered paths drop exactly the uncovered rows, the per-car closure equals a hand calculation, GST
rules, and the scenario switch adds exactly the closure and nothing when off."""
import numpy as np
import pytest

from engine import io_closure as ioc
from ingestion.etl import exiobase as ex


def test_power_series_equals_leontief_and_covered_paths():
    A = np.array([[0.1, 0.3, 0.0], [0.2, 0.1, 0.4], [0.0, 0.2, 0.1]], dtype=np.float32)
    f = np.array([0.5, 0.2, 1.0])
    m = ex.multipliers(A, f, tol=1e-12)
    assert m == pytest.approx(f @ np.linalg.inv(np.eye(3) - A.astype(float)), rel=1e-5)
    keep = np.array([True, False, True])
    A_cov = A.astype(float) * keep[:, None]          # purchases from product 2 removed
    assert ex.multipliers(A, f, tol=1e-12, keep=keep) == pytest.approx(f @ np.linalg.inv(np.eye(3) - A_cov), rel=1e-5)


def test_gwp_rows():
    assert ex.gwp("CO2 - combustion - air", "kg") == 1.0
    assert ex.gwp("CO2_bio - combustion - air", "kg") == 0.0
    assert ex.gwp("CH4 - combustion - air", "kg") == 29.8 and ex.gwp("CH4_bio - combustion - air", "kg") == 27.0
    assert ex.gwp("N2O - agriculture - air", "kg") == 273.0 and ex.gwp("HFC - air", "kg CO2-eq") == 1.0
    assert ex.gwp("NOx - combustion - air", "kg") == 0.0


@pytest.mark.skipif(not ioc.MULT.exists(), reason="EXIOBASE tables not built")
def test_closure_hand_calculation_and_gst():
    assert ioc.gst("compact-dzire-petrol", "petrol-E20") == 0.18
    assert ioc.gst("compact-city-ehev", "strong-hybrid") == 0.40
    assert ioc.gst("compact-tigor-bev", "BEV") == 0.05
    obs = ioc.prices()["compact-dzire-petrol"]
    dm = ioc.truncated_intensity()
    hand = np.mean(obs) / 1.18 * (1 - 0.04) / ioc.INR_PER_EUR_2024 * dm[ioc.MV]
    assert ioc.closure("compact-dzire-petrol", "petrol-E20")["total"][0] == pytest.approx(hand, rel=1e-12)
    bev = ioc.closure("compact-tigor-bev", "BEV")
    assert bev["total"][0] == pytest.approx(bev["basic_price_eur"][0] * (0.6 * dm[ioc.MV] + 0.4 * dm[ioc.BAT]))
    mc = ioc.closure("compact-tigor-bev", "BEV", n=500, seed=3)["total"]
    assert mc.min() < bev["total"][0] < mc.max()
    with pytest.raises(ValueError, match="no price"):
        ioc.closure("e3w-treo-bev", "BEV")


@pytest.mark.skipif(not ioc.MULT.exists(), reason="EXIOBASE tables not built")
def test_scenario_switch_adds_exactly_the_closure():
    from api import service
    from engine import scenario as scn
    sc = scn.resolve({"state": "IN-MH", "purchase_year": 2026})
    assert sc["io_closure"] is False
    off = service._run("compact-dzire-petrol", sc, 1)["lc"]
    on = service._run("compact-dzire-petrol", sc | {"io_closure": True}, 1)["lc"]
    add = ioc.closure("compact-dzire-petrol", "petrol-E20")["total"][0]
    assert "io_closure" not in off
    assert on["total"][0] - off["total"][0] == pytest.approx(add, rel=1e-9)
    assert on["cumulative"][0] - off["cumulative"][0] == pytest.approx(np.full_like(off["cumulative"][0], add))
    a = service.assess("compact-dzire-petrol", {"state": "IN-MH", "purchase_year": 2026, "io_closure": True},
                       uncertainty=False)
    assert "supply_chain_io" in {s["stage"] for s in a["stages"]}
    b = service.assess("compact-dzire-petrol", {"state": "IN-MH", "purchase_year": 2026}, uncertainty=False)
    assert "supply_chain_io" not in {s["stage"] for s in b["stages"]}
