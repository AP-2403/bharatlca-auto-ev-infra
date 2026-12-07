import copy
import json
from pathlib import Path

import pytest

from integration import geo, units
from integration.pedigree import Pedigree, gsd, sigma_ln
from integration.validate import check_process_payload, check_schema

SAMPLE = json.loads((Path(__file__).resolve().parent.parent / "db/seed/sample_synthetic.json").read_text())


def test_units():
    assert units.convert(0.5, "MWh", "kWh") == pytest.approx(500)
    assert units.convert(1, "t", "kg") == pytest.approx(1000)
    assert units.convert(3.6, "MJ", "kWh") == pytest.approx(1.0)
    assert units.convert(2, "tkm", "t*km") == pytest.approx(2)
    with pytest.raises(units.UnitError):
        units.convert(1, "kg", "kWh")


def test_geo():
    assert geo.normalise("Maharashtra") == "IN-MH"
    assert geo.normalise("IN-OR") == "IN-OD"
    assert geo.normalise("in-ka") == "IN-KA"
    assert geo.normalise("IN") == "IN"
    with pytest.raises(geo.GeoError):
        geo.normalise("Atlantis")


def test_pedigree():
    best = Pedigree(1, 1, 1, 1, 1)
    worst = Pedigree(5, 5, 5, 5, 5)
    assert gsd(best, 1.0) == pytest.approx(1.0)
    assert sigma_ln(worst) > sigma_ln(Pedigree(3, 3, 3, 3, 3)) > sigma_ln(best)
    assert best.mean == 1 and worst.mean == 5
    with pytest.raises(ValueError):
        Pedigree(0, 1, 1, 1, 1)


def test_sample_passes_all_checks():
    checks = check_process_payload(SAMPLE)
    assert all(c["passed"] for c in checks), checks


def test_schema_rejects_missing_pedigree():
    bad = copy.deepcopy(SAMPLE)
    del bad["processes"][0]["exchanges"][0]["pedigree"]
    assert not all(c["passed"] for c in check_schema("process", bad))


def test_unit_mismatch_fails():
    bad = copy.deepcopy(SAMPLE)
    bad["processes"][1]["exchanges"][0]["unit"] = "kg"   # electricity given in kg
    checks = check_process_payload(bad)
    assert any(c["check"] == "unit" and not c["passed"] for c in checks)


def test_aluminium_range_check():
    p = copy.deepcopy(SAMPLE)
    p["flows"] += [
        {"id": "aluminium-primary-ingot", "name": "Aluminium ingot", "kind": "technosphere", "unit": "kg"},
        {"id": "electricity-medium-voltage", "name": "Electricity MV", "kind": "technosphere", "unit": "kWh"},
    ]
    ex = {"flow_id": "electricity-medium-voltage", "direction": "input", "amount": 9.0, "unit": "kWh",
          "pedigree": {"reliability": 2, "completeness": 2, "temporal": 2, "geographic": 2, "technological": 2},
          "provenance": {"source_id": "synthetic-day1"}}
    p["processes"].append({"id": "smelter", "name": "smelter", "reference_flow_id": "aluminium-primary-ingot",
                           "reference_amount": 1, "reference_unit": "kg", "state_code": "IN-OD", "year": 2024, "is_synthetic": True,
                           "exchanges": [ex]})
    checks = check_process_payload(p)
    assert any(c["check"] == "range" and not c["passed"] for c in checks)   # 9 kWh/kg < 12.5
    ex["amount"] = 14.0
    assert all(c["passed"] for c in check_process_payload(p))
