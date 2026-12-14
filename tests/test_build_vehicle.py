"""Build-your-own vehicle (Assess `bom_overrides`, A-V-14..17). Runs on the in-git templates: no raw files needed.
The API says the engine's refusals in plain words (api/messages.py) and names the field of a malformed item."""
import math

import pytest
from fastapi.testclient import TestClient

from api import service as sv
from api.main import app
from engine.vehicle import build
from validation.cs_c_body import PT_GREET, elasticity

SC = {"state": "IN-MH", "purchase_year": 2026}


def toy():
    return {"vehicle": {"id": "car", "powertrain": "BEV", "kerb_mass_kg": 1000.0, "lab_energy": 0.15,
                        "lab_energy_unit": "kWh/km"},
            "bom": [{"component": "body", "material_flow_id": "steel", "mass_kg": 300.0},
                    {"component": "body", "material_flow_id": "steel", "mass_kg": 100.0},
                    {"component": "body", "material_flow_id": "plastic", "mass_kg": 50.0},
                    {"component": "chassis", "material_flow_id": "steel", "mass_kg": 200.0},
                    {"component": "other", "material_flow_id": "other", "mass_kg": 350.0}]}


MATS, COMPS = {"steel", "plastic", "aluminium"}, {"body", "chassis", "other"}


def test_build_scales_removes_adds_and_keeps_the_rest():
    base = toy()
    t, s = build(base, [{"component": "body", "material": "steel", "mass_kg": 200},
                        {"component": "body", "material": "plastic", "mass_kg": 0},
                        {"component": "body", "material": "aluminium", "mass_kg": 120}], MATS, COMPS, 0.7)
    body = [(ln["material_flow_id"], ln["mass_kg"]) for ln in t["bom"] if ln["component"] == "body"]
    assert body == [("steel", pytest.approx(150)), ("steel", pytest.approx(50)), ("aluminium", 120)]  # 3:1 kept
    assert [ln for ln in t["bom"] if ln["component"] in ("chassis", "other")] == base["bom"][3:]          # untouched
    dm = (200 + 120) - (400 + 50)
    assert s["mass_change_kg"] == pytest.approx(dm)
    assert t["vehicle"]["kerb_mass_kg"] == pytest.approx(1000 + dm)                                      # A-V-15
    assert sum(ln["mass_kg"] for ln in t["bom"]) == pytest.approx(t["vehicle"]["kerb_mass_kg"])
    assert t["vehicle"]["lab_energy"] == pytest.approx(0.15 * (1 + 0.7 * dm / 1000))                      # A-V-16
    assert base == toy()                                                                                  # copy only
    assert t["bom"][-1]["origin"] == "unknown" and t["bom"][-1]["provenance"]["source_id"] == "user-override"


@pytest.mark.parametrize("override,match", [
    ({"component": "roof", "material": "steel", "mass_kg": 1}, "unknown component"),
    ({"component": "body", "material": "alumina", "mass_kg": 1}, "not a material"),
    ({"component": "body", "material": "steel", "mass_kg": -1}, "mass_kg"),
    ({"component": "body", "material": "steel", "mass_kg": math.nan}, "mass_kg"),
    ({"component": "body", "material": "steel", "mass_kg": True}, "mass_kg"),
    ({"component": "body", "material": "steel"}, "required"),
    ({"component": "body", "material": "steel", "mass_kg": 800}, "30%"),            # +400 kg on a 1,000 kg car
])
def test_build_rejects(override, match):
    with pytest.raises(ValueError, match=match):
        build(toy(), [override], MATS, COMPS, 0.7)


def test_build_rejects_duplicates_and_empty():
    o = {"component": "body", "material": "steel", "mass_kg": 380}
    with pytest.raises(ValueError, match="twice"):
        build(toy(), [o, o], MATS, COMPS, 0.7)
    with pytest.raises(ValueError, match="non-empty"):
        build(toy(), [], MATS, COMPS, 0.7)


def test_materials_offered():
    ids = {m["id"] for m in sv.materials()}
    assert {"steel", "aluminium-wrought", "plastic-pp", "gfrp"} <= ids
    assert not ids & {"alumina", "aluminium-primary-ingot", "other", "li-ion-cells-bev", "vehicle-assembly",
                      "electricity-medium-voltage"}
    assert sv.materials()[0]["in_bom"]                                                   # catalogue materials first


def _body_steel(vid):
    return sum(b["mass_kg"] for b in sv.vehicle(vid)["bom"] if b["component"] == "body" and b["material"] == "steel")


def test_unchanged_override_gives_the_catalogue_result():
    vid = "compact-dzire-petrol"
    base = sv.assess(vid, SC, uncertainty=False)
    same = sv.assess(vid, SC, uncertainty=False,
                     bom_overrides=[{"component": "body", "material": "steel", "mass_kg": _body_steel(vid)}])
    assert same["total"]["median"] == pytest.approx(base["total"]["median"], rel=1e-12)
    assert same["built_vehicle"]["mass_change_kg"] == pytest.approx(0, abs=1e-9)
    assert "built_vehicle" not in base


@pytest.mark.parametrize("vid", ["compact-dzire-petrol", "compact-tigor-bev"])
def test_lighter_body_more_production_less_use(vid):
    steel = _body_steel(vid)
    al_now = sum(b["mass_kg"] for b in sv.vehicle(vid)["bom"]
                 if b["component"] == "body" and b["material"] == "aluminium-wrought")
    ov = [{"component": "body", "material": "steel", "mass_kg": 0.0},                    # all body steel ...
          {"component": "body", "material": "aluminium-wrought", "mass_kg": al_now + 0.55 * steel}]  # ... to Al (A-CSC-02)
    base = {s["stage"]: s["value"]["median"] for s in sv.assess(vid, SC, uncertainty=False)["stages"]}
    r = sv.assess(vid, SC, uncertainty=False, bom_overrides=ov)
    new = {s["stage"]: s["value"]["median"] for s in r["stages"]}
    b = r["built_vehicle"]
    assert b["mass_change_kg"] == pytest.approx(-0.45 * steel)
    e = elasticity(PT_GREET[sv.vehicle(vid)["powertrain"]])
    assert b["lab_energy"] == pytest.approx(b["base_lab_energy"] * (1 + e * b["mass_change_kg"] / b["base_kerb_mass_kg"]))
    assert new["materials"] > base["materials"]                                          # aluminium costs more per car
    assert new["use_energy"] / base["use_energy"] == pytest.approx(b["lab_energy"] / b["base_lab_energy"], rel=1e-9)
    assert sum(new.values()) == pytest.approx(r["total"]["median"])
    into_total = sum(lk["value"] for lk in r["sankey"]["links"] if lk["target"] == "total")
    assert into_total == pytest.approx(r["total"]["median"])


def test_api_materials_and_assess_with_overrides():
    api = TestClient(app)
    assert api.get("/materials").status_code == 200
    vid = "compact-dzire-cng"
    ov = [{"component": "body", "material": "steel", "mass_kg": 0.9 * _body_steel(vid)}]
    r = api.post("/assess", json={"vehicle_id": vid, "scenario": SC, "n_runs": 50, "bom_overrides": ov})
    assert r.status_code == 200, r.text
    assert r.json()["built_vehicle"]["changes"][0]["material"] == "steel" and r.json()["total"]["n"] == 50
    bad = api.post("/assess", json={"vehicle_id": vid, "scenario": SC,
                                    "bom_overrides": [{"component": "body", "material": "unobtainium", "mass_kg": 1}]})
    assert bad.status_code == 422 and bad.json()["detail"] == "Choose a material from the list."
    assert bad.json()["code"] == "invalid_input"
    assert api.post("/assess", json={"vehicle_id": "nope", "scenario": SC, "bom_overrides": ov}).status_code == 404


def test_build_one_cathode_chemistry_only_in_the_pack():
    t = toy()
    t["bom"].append({"component": "battery-pack", "material_flow_id": "cathode-lfp", "mass_kg": 50.0})
    mats, comps = MATS | {"cathode-lfp", "cathode-nmc811"}, COMPS | {"battery-pack"}
    with pytest.raises(ValueError, match="one cathode"):                              # LFP + NMC811 in one car
        build(t, [{"component": "battery-pack", "material": "cathode-nmc811", "mass_kg": 10}], mats, comps, 0.7)
    with pytest.raises(ValueError, match="only in battery-pack"):
        build(t, [{"component": "body", "material": "cathode-lfp", "mass_kg": 1}], mats, comps, 0.7)
    swapped, _ = build(t, [{"component": "battery-pack", "material": "cathode-lfp", "mass_kg": 0},
                           {"component": "battery-pack", "material": "cathode-nmc811", "mass_kg": 40}], mats, comps, 0.7)
    assert [ln["material_flow_id"] for ln in swapped["bom"] if ln["component"] == "battery-pack"] == ["cathode-nmc811"]


def test_api_rejects_mixed_pack_and_malformed_overrides():
    api = TestClient(app)
    vid = "compact-tigor-bev"
    mixed = [{"component": "battery-pack", "material": "cathode-nmc811", "mass_kg": 10}]
    r = api.post("/assess", json={"vehicle_id": vid, "scenario": SC, "uncertainty": False, "bom_overrides": mixed})
    assert r.status_code == 422 and "one cathode" in r.json()["detail"]
    swap = [{"component": "battery-pack", "material": "cathode-lfp", "mass_kg": 0},
            {"component": "battery-pack", "material": "cathode-nmc811", "mass_kg": 40}]
    r = api.post("/assess", json={"vehicle_id": vid, "scenario": SC, "uncertainty": False, "bom_overrides": swap})
    assert r.status_code == 200, r.text
    for bad in ({}, False, 0, "steel"):                                                   # not a list: no silent no-op
        r = api.post("/assess", json={"vehicle_id": vid, "scenario": SC, "uncertainty": False, "bom_overrides": bad})
        assert r.status_code == 422, bad
        assert r.json()["fields"] == [{"path": "bom_overrides", "message": "Send the changes as a list."}]
    for item, path in (("steel", "bom_overrides.0"), ({"component": "body", "mass_kg": 1}, "bom_overrides.0.material"),
                       ({"component": "body", "material": "steel", "mass_kg": -1}, "bom_overrides.0.mass_kg"),
                       ({"component": "body", "material": "steel", "mass_kg": True}, "bom_overrides.0.mass_kg"),
                       ({"component": "body", "material": "steel"}, "bom_overrides.0.mass_kg")):
        r = api.post("/assess", json={"vehicle_id": vid, "scenario": SC, "uncertainty": False, "bom_overrides": [item]})
        assert r.status_code == 422 and [f["path"] for f in r.json()["fields"]] == [path], item
    many = [{"component": "body", "material": "steel", "mass_kg": 1}] * 101
    r = api.post("/assess", json={"vehicle_id": vid, "scenario": SC, "uncertainty": False, "bom_overrides": many})
    assert r.status_code == 422 and "100" in r.json()["fields"][0]["message"]
    heavy = [{"component": "body", "material": "steel", "mass_kg": 2000}]                 # far beyond +30% of kerb mass
    r = api.post("/assess", json={"vehicle_id": vid, "scenario": SC, "uncertainty": False, "bom_overrides": heavy})
    assert r.status_code == 422 and "30%" in r.json()["detail"]
    r = api.post("/assess", json={"vehicle_id": vid, "scenario": SC, "uncertainty": False, "bom_overrides": []})
    assert r.status_code == 200 and "built_vehicle" not in r.json()                      # empty list: catalogue car


def test_contract_states_override_rules():
    from pathlib import Path

    import yaml
    spec = yaml.safe_load(Path("contracts/api/openapi.yaml").read_text(encoding="utf-8"))
    assert "/materials" in spec["paths"] and "built_vehicle" in spec["components"]["schemas"]["AssessResult"]["properties"]
    bo = spec["components"]["schemas"]["AssessRequest"]["properties"]["bom_overrides"]
    assert bo["maxItems"] == 100
    assert set(bo["items"]["required"]) == {"component", "material", "mass_kg"}
    assert bo["items"]["properties"]["mass_kg"]["minimum"] == 0


def test_release_refresh_clears_the_material_allowlist():                               # keep last: reloads the model
    from ingestion.contribute import refresh_engine
    sv.materials()
    assert sv._materials.cache_info().currsize == 1
    refresh_engine()
    assert sv._materials.cache_info().currsize == 0
