"""EF 3.1 indicators beyond GWP100 (engine/indicators.py, ingestion/etl/indicators.py): characterisation equals a hand
calculation, BRSR ratios equal the printed figures, every process has a class, the use phase follows the GWP use
stage, minerals come from the BOM, and the per-km result is the lifetime result / km."""
import pytest

from engine import indicators as ind
from ingestion.etl import indicators as etl

pytestmark = pytest.mark.skipif(not ind.available(), reason="indicator factors not built")
SC = {"state": "IN-MH", "purchase_year": 2026, "functional_unit": "vehicle"}


def test_characterisation_by_hand():
    c = ind.factors()["characterisation"]
    inv = {"nox": 1.0, "sox": 0.0, "pm25": 0.0, "nh3": 0.0, "water": {"IN": 1.0, "CN": 1.0}}
    s = ind.characterise(inv, {"copper": 2.0, "neodymium": 5.0})
    assert s["pm"] == pytest.approx(c["pm"]["factors"]["nox"]["cf"])
    assert s["acidification"] == pytest.approx(c["acidification"]["factors"]["nox"]["cf"]) == pytest.approx(0.74)
    assert s["water"] == pytest.approx(29.4 + 42.4)                      # AWARE India, China (EF 3.1)
    assert s["resources"] == pytest.approx(2.0 * 0.00137)              # no EF factor for neodymium: not counted
    assert c["pm"]["factors"]["pm25"]["cf"] > c["pm"]["factors"]["nh3"]["cf"] > c["pm"]["factors"]["sox"]["cf"]


def test_brsr_ratios_are_the_printed_figures():
    r = ind.factors()["ratios"]
    assert r["electricity"]["sox"] == pytest.approx(1247429.06 / 309007966.99)          # NTPC p.21
    assert r["electricity"]["water"] == pytest.approx(967549046.55 / 309007966.99 / 1000)
    assert r["steel"]["nox"] == pytest.approx(27e3 / 64e6)                               # Tata Steel standalone
    assert r["aluminium"]["pm25"] == pytest.approx(10.51e3 / 24.91e6)                    # Hindalco
    e = r["electricity"]
    assert r["assembly"]["sox"] == pytest.approx((3 + e["sox"] * 350024) / (297556 + 350024))   # Maruti + Scope 2
    assert etl._near("Stack NOx Kilotonnes/year 27 24 35 32", "NOx", "27")
    assert not etl._near("NOx Kilotonnes/year 127", "NOx", "27")


def test_every_process_has_a_class():
    from api import service
    for p in service._model()[0].processes:
        assert ind.process_class(p.id) in ind.factors()["ratios"], p.id


def test_compositions():
    comp = ind.factors()["composition"]
    assert sum(comp["cathode-lfp"].values()) < 1 and comp["cathode-lfp"]["lithium"] == pytest.approx(6.94 / 157.75, rel=1e-3)
    assert comp["battery-lead-acid"]["lead"] == 0.69


def test_assess_other_indicators():
    from api import service
    a = service.assess("compact-tigor-bev", SC, uncertainty=False)
    o = {x["indicator"]: x for x in a["other_indicators"]}
    assert set(o) == {"pm", "acidification", "water", "resources", "inventory"}
    for k in ("pm", "acidification", "water", "resources"):
        assert o[k]["total"] == pytest.approx(sum(s["value"] for s in o[k]["stages"])) and o[k]["total"] > 0
    # BEV use: generation CO2 x NTPC ratios
    r1 = service._run("compact-tigor-bev", service.scn.resolve(SC), 1)
    gen = float(r1["lc"]["stages"]["use"][0]) / r1["u"].grid_lc
    e = ind.factors()["ratios"]["electricity"]
    use = next(s["value"] for s in o["acidification"]["stages"] if s["stage"] == "use_energy")
    assert use == pytest.approx(gen * (e["nox"] * 0.74 + e["sox"] * 1.31))
    # resources only from materials, battery and replaced parts
    assert {s["stage"] for s in o["resources"]["stages"] if s["value"]} <= {"materials", "components_battery", "maintenance"}
    km = service.assess("compact-tigor-bev", SC | {"functional_unit": "vehicle_km"}, uncertainty=False)
    ok = {x["indicator"]: x for x in km["other_indicators"]}
    assert ok["water"]["total"] == pytest.approx(o["water"]["total"] / 150000) and ok["water"]["unit"].endswith("/km")


def test_ice_use_has_tailpipe_and_fuel_supply():
    from api import service
    o = {x["indicator"]: x for x in service.assess("compact-dzire-petrol", SC, uncertainty=False)["other_indicators"]}
    inv = o["inventory"]["inventory"]
    assert inv["nox_kg"] > 150000 * 0.06 / 1000                       # BS VI tailpipe NOx alone
    cng = {x["indicator"]: x for x in service.assess("compact-dzire-cng", SC, uncertainty=False)["other_indicators"]}
    assert cng["acidification"]["total"] < o["acidification"]["total"]   # no ethanol NH3, little SO2
