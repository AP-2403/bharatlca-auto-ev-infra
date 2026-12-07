"""Validation report (validation/report.py): method sensitivities behave as documented."""
import pytest

from ingestion.etl import greet

pytestmark = pytest.mark.skipif(not greet.G2.exists(), reason="GREET absent")


def test_allocation_sensitivity_small_and_signed():
    from validation import report
    a = report.allocation()
    assert a["grain"]["maize"] == (pytest.approx(59.9, abs=0.05), 56.3)
    assert a["blend"][1] < a["blend"][0]
    for r in a["cars"]:
        assert -0.01 < r["alt"] / r["total"] - 1 < 0


def test_render_has_the_four_pdf_checks():
    from validation import report
    c = {"mass": [{"id": "x", "dev": 0.0}], "stages": [{"dev": 0.0, "cum_end": 0.0}], "km": 0.0, "grid": None}
    g = {"chem": "NMC622", "wh_per_kg": 181.9, "kg_per_kwh": 67.2}
    b = {"gkm": [{"id": v, "g_per_km": 150, "lo": 90, "hi": 300, "mean": 150, "within": True, "dev_mean": 0.0,
                  "no_ref": 123, "span": (100, 200)} for v in report.ORDER], "ref_gkm": 27,
         "bev_vs_petrol": [], "production": [{"id": v, "glider_per_kg": 4, "lo": 3, "hi": 5, "dev": 0.0,
                                               "battery_per_kwh": None, "battery": 1} for v in report.ORDER],
         "greet_pack": {"greet": g, "ours": 70, "after_wh_per_kg": 69, "after_us_cells": 68, "dev": 0.04,
                        "dev_reconciled": 0.01}}
    m = {"base": dict.fromkeys(report.ORDER, 1.0), "eol_cff": dict.fromkeys(report.ORDER, 0.9),
         "allocation": {"grain": {"maize": (1, 1)}, "ethanol": (1, 1), "blend": (1, 1), "cars": []},
         "grid": {"IN-KA": (1, 1, 0.3, 0.3)}}
    md = report.render(c, b, m)
    for h in ("## 1 Consistency", "## 2 Benchmarks", "## 3 AI extraction", "## 4 Method sensitivity"):
        assert h in md
