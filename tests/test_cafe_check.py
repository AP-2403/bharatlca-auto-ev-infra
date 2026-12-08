"""CAFE III cross-check (validation/cafe_check.py): CAFE accounting per car, from the draft notification."""
import pytest

from validation import cafe_check as cc


def test_regulatory_accounting():
    petrol = cc.regulatory({"powertrain": "petrol-E20", "lab_energy": 0.039761})
    assert petrol["fc"] == pytest.approx(3.9761) and petrol["fc_eff"] == pytest.approx(3.9761 * 0.92)
    cng = cc.regulatory({"powertrain": "CNG", "lab_energy": 0.028066})
    assert cng["fc"] == pytest.approx(2.8066 * 1.1563) and cng["cnf"] == 0.05 and cng["v"] == 1
    bev = cc.regulatory({"powertrain": "BEV", "lab_energy": 0.089636})
    assert bev["fc"] == pytest.approx(8.9636 * 0.1028) and bev["v"] == 3.0
    assert cc.regulatory({"powertrain": "strong-hybrid", "lab_energy": 0.036684})["v"] == 2.0


def test_span_wording():
    assert cc._span([0.38]) == "38% lower" and cc._span([-0.04, -0.04]) == "4% higher"
    assert cc._span([0.05, 0.44]) == "5% to 44% lower" and cc._span([-0.1, -0.02]) == "2% to 10% higher"
    assert cc._span([-0.05, 0.2]) == "between 5% higher and 20% lower"


def test_e20_cnf_comparison():
    f = cc.fuels()
    assert 0 < f["e20_luc_on"]["reduction"] < f["e20_luc_off"]["reduction"] < 0.2
