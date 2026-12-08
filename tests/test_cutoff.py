"""PDF §4.1 cut-off rule on the CS-A vehicles (validation/cutoff.py)."""
import pytest

from ingestion.etl import greet

pytestmark = pytest.mark.skipif(not greet.G2.exists(), reason="GREET absent")


def test_cs_a_cutoff_rule():
    from validation import cutoff
    rows = cutoff.check()
    assert len(rows) == 4
    for r in rows:
        assert r["passed"], r
        assert 0 < r["mass_sum"] < 0.05 and 0 < r["gwp_sum"] < 0.05
