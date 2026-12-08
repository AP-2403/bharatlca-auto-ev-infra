"""PDF §4.1: fossil, biogenic and land-use GHGs reported separately (A-U-20, A-N2-14)."""
import pytest

from fuels import cng


@pytest.fixture(scope="module")
def svc():
    from api import service
    return service


def _split(svc, vid, **sc):
    r = svc.assess(vid, {"state": "IN-MH", "purchase_year": 2026} | sc, uncertainty=False)
    g = {k: v["median"] for k, v in r["ghg_split"].items()}
    return r["total"]["median"], g


def test_parts_sum_to_total(svc):
    for vid in ("compact-dzire-petrol", "compact-dzire-cng", "compact-city-ehev", "compact-tigor-bev"):
        tot, g = _split(svc, vid)
        assert sum(g.values()) == pytest.approx(tot), vid
        assert g["fossil"] > 0


def test_luc_only_with_ethanol_luc(svc):
    tot, g = _split(svc, "compact-dzire-petrol")
    assert g["luc"] > 0 and g["biogenic"] == 0
    tot0, g0 = _split(svc, "compact-dzire-petrol", include_luc=False)
    assert g0["luc"] == 0
    assert tot - tot0 == pytest.approx(g["luc"], rel=1e-9)          # LUC part = what the toggle removes
    assert _split(svc, "compact-tigor-bev")[1]["luc"] == 0


def test_cbg_slip_is_biogenic(svc):
    _, g = _split(svc, "compact-dzire-cng", cng_source="cbg")
    assert g["biogenic"] > 0 and g["luc"] == 0
    assert _split(svc, "compact-dzire-cng")[1]["biogenic"] == 0        # default mix has no CBG
    assert cng.slip_g_per_mj(0.005, 1.0) == pytest.approx(0.005 * 20 * 27.0)
    assert cng.slip_g_per_mj(0.005, 0.0) == pytest.approx(0.005 * 20 * 29.8)
