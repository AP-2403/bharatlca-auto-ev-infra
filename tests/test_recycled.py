"""engine/recycled.py: recycled content (PDF §3 Scenarios; BWMR rule 4(14) battery minimum as default)."""
import pytest

from ingestion.etl import greet

pytestmark = pytest.mark.skipif(not greet.G2.exists() and not __import__("pathlib").Path(
    "data/processed/snapshot/greet_battery.recycling.json").exists(), reason="no GREET data")


@pytest.fixture(scope="module")
def svc():
    from api import service
    return service


def test_default_is_bwmr_minimum():
    from engine import recycled
    assert recycled.battery_share({"purchase_year": 2026}) == 0.0
    assert recycled.battery_share({"purchase_year": 2030}) == 0.20
    assert recycled.battery_share({"purchase_year": 2030, "recycled_content": 0.5}) == 0.5
    assert recycled.battery_share({"purchase_year": 2030, "recycled_content": 0.1}) == 0.20     # floor (A-N7-19)
    with pytest.raises(ValueError):
        recycled.battery_share({"purchase_year": 2030, "recycled_content": 1.5})


def test_battery_delta_hand_calc(svc):
    from engine import recycled
    from engine.vehicle import producers
    from ingestion.etl import greet_battery
    sysm = svc._model()[0]
    bom = svc._vehicle("compact-tigor-bev")["bom"]
    rec = greet_battery.recycling()["LFP"]
    y = rec["yield"]
    Y = sum(y.values())
    g = sum(ln["mass_kg"] for ln in bom if ln.get("component") == "battery-pack" and ln["material_flow_id"] == "graphite")
    m = g / y["graphite"]
    ev = {"Li2CO3": greet_battery.recycling()["virgin"]["Li2CO3"],
          "graphite": sysm.solve({producers(sysm)["graphite"]: 1.0}).score("gwp100")}
    want = -0.2 * m * sum(y[p] / Y * (ev[p] - rec["burden_kg_per_kg_cells"] / Y) for p in ("Li2CO3", "graphite"))
    assert recycled.battery_delta(sysm, bom, 0.2) == pytest.approx(want)
    assert recycled.battery_delta(sysm, bom, 0.2, "cff") == pytest.approx(0.2 * want)      # CFF: x A
    assert want < 0                                                                         # recycled is lower here
    assert recycled.battery_delta(sysm, svc._vehicle("compact-dzire-petrol")["bom"], 0.2) == 0.0


def test_metals_share_moves_production(svc):
    from engine import recycled
    base = svc._model()[0]
    s0 = recycled.with_metals(base, 0.0)
    s1 = recycled.with_metals(base, 1.0)
    for pid in recycled.METALS:
        b = base.solve({pid: 1.0}).score("gwp100")
        a0, a1 = s0.solve({pid: 1.0}).score("gwp100"), s1.solve({pid: 1.0}).score("gwp100")
        assert a0 == pytest.approx(b) and a1 < a0, pid                         # r = 0 is the inventory as built
    steel = "steel-automotive-in-2023"
    ids = {e.id for e in base.exchanges}
    assert all(e.id in ids or e.id > max(ids) for e in s1.exchanges)             # existing ids kept (CRN)
    # steel starts at 0 % scrap, so 0.5 sits halfway (linear in the share)
    h = recycled.with_metals(base, 0.5).solve({steel: 1.0}).score("gwp100")
    assert h == pytest.approx((s0.solve({steel: 1.0}).score("gwp100") + s1.solve({steel: 1.0}).score("gwp100")) / 2)


def test_assess_scenarios(svc):
    sc = {"state": "IN-MH", "purchase_year": 2030}
    tot = lambda extra: svc.assess("compact-tigor-bev", sc | extra, uncertainty=False)["total"]["median"]
    t_default, t0, t_hi = tot({}), tot({"recycled_content": 0.0}), tot({"recycled_content": 0.5})
    assert t_hi < t0
    assert t_default == pytest.approx(t0)  # r = 0 is the default (floor: BWMR 20 % in 2030, metals as built)
    petrol = lambda extra: svc.assess("compact-dzire-petrol", sc | extra, uncertainty=False)["total"]["median"]
    assert petrol({}) == pytest.approx(petrol({"recycled_content": None}))
    assert petrol({"recycled_content": 0.5}) < petrol({})
