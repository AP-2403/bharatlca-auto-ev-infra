"""BRSR Principle 6 rule-based parser -> OEM plant-gate assembly per vehicle (Round 1 PDF Table 5, N3 fallback)."""
import pytest

from ingestion.etl import brsr
from validation import cs_a_production as cs

MSIL = brsr.RAW / brsr.OEMS["msil"]["file"]
pytestmark = pytest.mark.skipif(not MSIL.exists(), reason="MSIL integrated report absent")


def test_msil_principle6_values_and_triangulation():
    from ingestion.etl.cea_baseline import sha256
    assert sha256(MSIL) == brsr.OEMS["msil"]["sha256"]
    v = brsr.read("msil")
    assert v["scope1_t"] == 297_556 and v["scope2_t"] == 350_024 and v["energy_gj"] == 7_737_543
    assert v["vehicles"] == 2_347_792                                    # FY 2025-26 production record
    assert v["t_per_vehicle"] == pytest.approx(0.2758, abs=1e-4)
    assert v["t_per_vehicle"] == pytest.approx(v["ghg_t_per_vehicle"], abs=0.006)   # reported 0.28
    assert v["pages"]["scope1_t"] == 164


def test_template_and_average():
    from integration.validate import check_process_payload
    t, info = brsr.build_template()
    assert all(c["passed"] for c in check_process_payload(t))
    ids = {p["id"]: p for p in t["processes"]}
    assert ids["vehicle-assembly-msil-in-2025"]["gapfill_level"] == 1
    avg = next(p for k, p in ids.items() if k.startswith("vehicle-assembly-in-avg-"))
    assert avg["gapfill_level"] == 2
    if info["avg"]["oems"] == ("msil",):
        assert info["avg"]["t_per_vehicle"] == pytest.approx(info["msil"]["t_per_vehicle"])
    for p in t["processes"]:
        assert all(e["provenance"]["quoted_span"] for e in p["exchanges"])


def test_assembly_follows_gap_filling_order():
    ids = {"vehicle-assembly-msil-in-2025", "vehicle-assembly-in-avg-2025", cs.GREET_ASSEMBLY}
    assert cs.assembly_process("compact-dzire-petrol", ids) == ("vehicle-assembly-msil-in-2025", 1)
    assert cs.assembly_process("compact-city-ehev", ids) == ("vehicle-assembly-in-avg-2025", 2)    # Honda: no BRSR
    assert cs.assembly_process("compact-city-ehev", {cs.GREET_ASSEMBLY}) == (cs.GREET_ASSEMBLY, 4)


TML = brsr.RAW / brsr.OEMS["tml"]["file"]


@pytest.mark.skipif(not TML.exists(), reason="Tata Motors integrated report absent")
def test_tata_passenger_vehicles_by_difference():
    """A-M-26: standalone BRSR is CV only; PV = ESG Databook group (TML + TMPVL + TPEML) minus standalone."""
    v = brsr.read("tml")
    cv, g = v["standalone"], v["group"]
    assert (cv["scope1_t"], cv["scope2_t"], cv["energy_gj"]) == (43_754, 131_407, 1_787_238)
    assert cv["vehicles"] == pytest.approx(379_136, abs=1)
    assert (g["vehicles"], g["scope1_t"], g["scope2_t"]) == (935_868, 70_746, 214_289)
    assert v["vehicles"] == g["vehicles"] - cv["vehicles"]
    assert v["t_per_vehicle"] == pytest.approx((70_746 + 214_289 - 43_754 - 131_407) / 556_732, rel=1e-6)
    assert v["t_per_vehicle"] < cv["t_per_vehicle"]                    # cars below trucks and buses
    assert cs.assembly_process("compact-tigor-bev", {"vehicle-assembly-tml-in-2024", cs.GREET_ASSEMBLY}) == \
        ("vehicle-assembly-tml-in-2024", 1)
