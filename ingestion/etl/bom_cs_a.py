"""CS-A vehicle + BOM templates: Indian OEM specifications (tier 2) x GREET BOM structure (tier 3).

Round 1 PDF Table 5 (components): "Published BOMs of India-sold vehicles, ACMA, OEM disclosures (2); GREET BOMs (3)".
No full material BOM of an India-sold car is public, so (gap-filling, PDF §5):
  * vehicle definition (kerb mass, MIDC energy, battery kWh) = OEM disclosures   (ingestion/etl/vehicles_in.py)
  * material structure                                       = GREET2 'Car'       (ingestion/etl/greet_car.py)

    BOM(p) = s * GREET glider lines(p') + traction pack + 12 V battery + fluids (+ CNG kit)
    s      = (kerb - pack - 12 V - fluids - kit) / GREET glider mass(p')          (A-V-08)
    p'     = ICEV for petrol-E20 and CNG, HEV for strong-hybrid, EV for BEV

  traction pack  BEV: gross kWh / GREET EV-150 pack specific energy of the chemistry; HEV: GREET HEV Li-ion mass
  CNG kit        kerb(CNG) - kerb(petrol) of the same model, as steel in 'other' (A-V-02)

Assumptions register:
  A-V-07  Kerb mass is matched by the BOM (fuel in the tank, ~2-3 % of kerb, is not separated).
  A-V-08  One scale factor per vehicle on all GREET glider lines (mass-based scaling, as Bieker 2021 App. A.1).
  A-V-09  Origin (N6): cell materials (cathode, graphite, electrolyte, cell foils, electronics) 'imported'
          (Round 1 PDF §1: cells mostly imported); everything else 'unknown' until N3/N6 supplier data.
  A-V-10  Chemistry: Tigor EV LFP (CS-B switches to NMC811); City e:HEV NMC622. Neither OEM states it.
  A-V-11  12 V lead-acid battery and fluids keep GREET masses (not scaled).
  A-V-12  battery_id is a placeholder in the draft Battery Pack Aadhaar spirit ('BPA-DRAFT:<vehicle>'), not a
          real BPAN; to be replaced by the OEM-issued number.

Run:  python -m ingestion.etl.bom_cs_a     -> data/templates/vehicles/<vehicle id>.json
"""
from __future__ import annotations

import json

from ingestion.etl import greet, greet_car, vehicles_in

OUT_DIR = greet.ROOT / "data" / "templates" / "vehicles"
GREET_PT = {"petrol-E20": "ICEV", "CNG": "ICEV", "strong-hybrid": "HEV", "BEV": "EV"}
CHEM = {"BEV": "LFP", "strong-hybrid": "NMC622"}
IMPORTED = {"cathode-lfp", "cathode-nmc622", "cathode-nmc811", "graphite", "electrolyte", "electronics-board"}


def vehicles() -> dict[str, dict]:
    d, c, t = vehicles_in.dzire(), vehicles_in.city(), vehicles_in.tigor_ev()
    return {"petrol-E20": d["petrol-E20"], "CNG": d["CNG"], "strong-hybrid": c["strong-hybrid"], "BEV": t}


def _prov(source_id: str, page: str, table_ref: str, span: str) -> dict:
    return {"source_id": source_id, "page": page, "table_ref": table_ref, "quoted_span": span[:500]}


def build(powertrain: str) -> dict:
    vs = vehicles()
    v = vs[powertrain]
    gp = GREET_PT[powertrain]
    greet_prov = _prov(greet.SOURCE_ID, "GREET2 'Car'", f"component shares + material composition, {gp} conventional",
                       f"GREET 2025 Rev1 {gp} glider scaled to {v['name']} kerb mass (A-V-08)")
    lines: list[dict] = []

    def add(component: str, mat: str, kg: float, prov: dict, battery_id: str | None = None) -> None:
        if kg <= 0:
            return
        ln = {"component": component, "material_flow_id": mat, "mass_kg": round(kg, 4),
              "origin": "imported" if (component == "battery-pack" and mat in IMPORTED) else "unknown",
              "provenance": prov}
        if battery_id:
            ln["battery_id"] = battery_id
        lines.append(ln)

    pack_kg, pack_info = 0.0, None
    if powertrain in CHEM:
        chem = CHEM[powertrain]
        bid = f"BPA-DRAFT:{v['id']}"
        if powertrain == "BEV":
            pk = greet_car.pack(chem, "EV")
            pack_kg = v["battery_kwh"] * 1000 / pk["wh_per_kg"]
            span = (f"{v['battery_kwh']:.0f} kWh / {pk['wh_per_kg']:.1f} Wh/kg (GREET EV-150 {chem} pack) "
                    f"= {pack_kg:.0f} kg")
        else:
            pk = greet_car.pack(chem, "HEV")
            pack_kg = greet_car.batteries("HEV")["li_ion_kg"]
            span = f"GREET HEV Li-ion pack mass {pack_kg:.1f} kg, {chem} composition; {v['battery_kwh']} kWh (A-V-05)"
        prov = _prov(greet.SOURCE_ID, "GREET2 'Car' rows 314-346", f"Li-ion pack composition, {chem}", span)
        for mat, f in pk["composition"].items():
            add("battery-pack", mat, pack_kg * f, prov, bid)
        pack_info = {"chemistry": chem, "mass_kg": pack_kg}

    b = greet_car.batteries(gp)
    add("other", "battery-lead-acid", b["lead_acid_kg"],
        _prov(greet.SOURCE_ID, "GREET2 'Car' row 17", "12 V lead-acid battery weight", f"{b['lead_acid_kg']:.1f} kg (A-V-11)"))
    fl = greet_car.fluids(gp)
    for name, kg in fl.items():
        add("fluids", name, kg, _prov(greet.SOURCE_ID, "GREET2 'Car' rows 35-39", "fluids weight", f"{name} {kg:.2f} kg"))
    kit = 0.0
    if powertrain == "CNG":
        kit = v["kerb_mass_kg"] - vs["petrol-E20"]["kerb_mass_kg"]
        add("other", "steel", kit, _prov(v["source_id"], v["page"], v["table_ref"],
                                         f"CNG kit = kerb CNG - kerb petrol = {kit:.0f} kg (A-V-02)"))

    glider_target = v["kerb_mass_kg"] - pack_kg - b["lead_acid_kg"] - sum(fl.values()) - kit
    g_lines = greet_car.bom(gp)
    s = glider_target / sum(ln["mass_kg"] for ln in g_lines)
    for ln in g_lines:
        add(ln["component"], ln["material_flow_id"], s * ln["mass_kg"], greet_prov)

    kerb_prov = v.get("kerb_provenance")
    vehicle = {"id": v["id"], "name": v["name"], "segment": "compact-car", "powertrain": powertrain,
               "kerb_mass_kg": v["kerb_mass_kg"], "lab_energy": round(v["lab_energy"], 6),
               "lab_energy_unit": v["lab_energy_unit"], "lab_cycle": "MIDC",
               "provenance": _prov(v["source_id"], v["page"] + (f"; kerb mass: {kerb_prov['source_id']} p.{kerb_prov['page']}"
                                                              if kerb_prov else ""), v["table_ref"],
                                   v["quoted_span"] + (f" | {kerb_prov['quoted_span']}" if kerb_prov else ""))}
    if "battery_kwh" in v:
        vehicle["battery_kwh"] = v["battery_kwh"]
    return {"template_version": "1.0", "submitter": "etl:ingestion.etl.bom_cs_a", "vehicle": vehicle, "bom": lines,
            "_meta": {"greet_powertrain": gp, "scale": s, "glider_kg": glider_target, "pack": pack_info}}


def templates() -> dict[str, dict]:
    return {pt: build(pt) for pt in GREET_PT}


def main() -> int:
    from integration.validate import check_bom_payload

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    sources = {greet.SOURCE_ID, vehicles_in.DZIRE_SOURCE, vehicles_in.TIGOR_SOURCE, vehicles_in.CITY_SOURCE,
               vehicles_in.TIGOR_MANUAL_SOURCE}
    for pt, t in templates().items():
        meta = t.pop("_meta")
        flows = {b["material_flow_id"]: "kg" for b in t["bom"]}      # material catalogue: next step
        bad = [c for c in check_bom_payload(t, flows, sources) if not c["passed"]]
        by = {}
        for b in t["bom"]:
            by[b["component"]] = by.get(b["component"], 0) + b["mass_kg"]
        print(f"{pt:13s} {t['vehicle']['id']:22s} kerb {t['vehicle']['kerb_mass_kg']:.0f} kg, GREET {meta['greet_powertrain']} "
              f"x{meta['scale']:.3f}: " + ", ".join(f"{k} {v:.0f}" for k, v in sorted(by.items(), key=lambda kv: -kv[1])))
        if bad:
            print("  FAILED:", bad)
            return 1
        (OUT_DIR / f"{t['vehicle']['id']}.json").write_text(json.dumps(t, indent=2) + "\n")
    print(f"-> {OUT_DIR.relative_to(greet.ROOT)}: 4 vehicle templates, all BOM checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
