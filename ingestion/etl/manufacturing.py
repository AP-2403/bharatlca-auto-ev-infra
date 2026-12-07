"""Manufacturing processes: vehicle assembly and Li-ion cell manufacturing (Round 1 PDF Table 4 'Processes';
Table 5 Manufacturing: "BRSR plant energy and emission intensities; unit-process models (2)", fallback literature).

  vehicle-assembly-greet-in-2023   GREET2 Vehi_ADR assembly stages per vehicle (paint production, painting,
                                   HVAC & lighting, heating, material handling, welding, compressed air), electricity
                                   re-run with Indian electricity. Unit-process FALLBACK until the OEMs' BRSR plant
                                   intensities are loaded (A-M-21). Stamping is inside 'steel' (catalogue, A-M-12).
  li-ion-cells-{bev,hev}-greet-cn-2023
                                   GREET2 Battery_Assembly 'Lithium Ion LDV BEV / HEV per kWh' (cell production and
                                   pack assembly energy), per kWh of capacity, electricity re-run to China with GREET's
                                   own assembly-location grid, because cells are imported (A-V-09, A-M-20).

Re-run (as ingestion/etl/greet.py):  X' = X - E * x_from + E * x_to  for CO2 (incl. VOC, CO carbon), CH4, N2O.

Assumptions register:
  A-M-20  Imported cells are made in China: GREET Battery_Assembly electricity re-based from the US mix to GREET's
          China grid (Battery_Assembly rows 17-35). Cell materials keep A-M-16. Other origins (Korea, Japan) are
          N6 switches (same GREET rows).
  A-M-21  Until BRSR is loaded: assembly energy per vehicle = GREET US mid-size car (not scaled to vehicle mass),
          including natural-gas space heating (conservative for Indian plants); electricity re-based to India.
  A-M-22  HEV packs use GREET's HEV cell-production parameters (thin electrodes, small cells: more energy per kWh).

Run:  python -m ingestion.etl.manufacturing     -> data/templates/manufacturing_in_2023.json
"""
from __future__ import annotations

import json

from ingestion.etl import greet
from ingestion.etl.greet import G2, ROOT, SOURCE_ID, GreetFormatError, _cell, _emissions, _find_row, _sheet

OUT = ROOT / "data" / "templates" / "manufacturing_in_2023.json"
GAS = ("co2", "ch4", "n2o")
ADR_STAGES = {   # name -> (summary column, section-3 column)
    "Paint Production": (1, 1), "Vehicle Assembly - Painting": (2, 3), "Vehicle Assembly - HVAC & Lighting": (3, 5),
    "Vehicle Assembly - Heating": (4, 7), "Vehicle Assembly - Material Handling": (5, 9),
    "Vehicle Assembly - Welding": (6, 11), "Vehicle Assembly - Compressed Air": (7, 13)}
CELLS = {   # flow -> (summary column, section-3 column, label)
    "li-ion-cells-bev": (5, 5, "Lithium Ion LDV BEV per kWh"),
    "li-ion-cells-hev": (6, 7, "Lithium Ion LDV HEV per kWh")}


def _rebase(g: dict, e: float, x_from: dict, x_to: dict) -> dict[str, float]:
    """grams -> kg after moving electricity e (mmBtu) from grid x_from to x_to (g/mmBtu)."""
    out = {k: (g[k] - e * x_from[k] + e * x_to[k]) / 1000 for k in GAS}
    out["ghg"] = out["co2"] + greet.GWP_CH4 * out["ch4"] + greet.GWP_N2O * out["n2o"]
    return out


def assembly() -> dict:
    """GREET (US) assembly per vehicle: emissions (g), electricity (mmBtu), per stage."""
    adr = _sheet(G2, "Vehi_ADR")
    stages = {}
    for name, (cs, c3) in ADR_STAGES.items():
        if str(adr[107][cs]).strip() != name or str(adr[61][c3]).strip() != name:
            raise GreetFormatError(f"Vehi_ADR: {name} columns moved")
        stages[name] = {"greet": _emissions(adr, 116, cs), "elec": _cell(adr, 77, c3, "Electricity")}
    if "per vehicl" not in str(adr[71][0]):
        raise GreetFormatError("Vehi_ADR: energy is no longer per vehicle")
    tot = {k: sum(s["greet"][k] for s in stages.values()) for k in (*GAS, "ghg")}
    return {"greet": tot, "elec_in_mmbtu": sum(s["elec"] for s in stages.values()), "stages": stages}


def china_electricity() -> dict[str, float]:
    """GREET's China grid for battery assembly (g per mmBtu electricity); US column cross-checked with greet.py."""
    ba = _sheet(G2, "Battery_Assembly")
    if str(ba[15][2]) != "US" or str(ba[15][3]) != "China":
        raise GreetFormatError("Battery_Assembly: grid columns moved")
    if _cell(ba, 12, 1, "Production share") != 1.0:
        raise GreetFormatError("Battery_Assembly: GREET default assembly location is no longer 100 % US")
    rows = {k: _find_row(ba, lab, 17) for k, lab in
            (("co2", "CO2 (w/ C in VOC & CO)"), ("ch4", "CH4"), ("n2o", "N2O"), ("ghg", "GHGs"))}
    us = {k: _cell(ba, r, 2) for k, r in rows.items()}
    if abs(us["ghg"] / greet.us_electricity()["ghg"] - 1) > 0.01:
        raise GreetFormatError("Battery_Assembly US grid differs from the GREET US mix used elsewhere")
    return {k: _cell(ba, r, 3) for k, r in rows.items()}


def cells() -> dict[str, dict]:
    ba = _sheet(G2, "Battery_Assembly")
    out = {}
    for flow, (cs, c3, lab) in CELLS.items():
        if lab not in str(ba[92][cs]) or lab not in str(ba[47][c3]) or "per kWh" not in str(ba[57][c3]):
            raise GreetFormatError(f"Battery_Assembly: {lab} columns moved")
        out[flow] = {"greet": _emissions(ba, 101, cs), "elec_in_mmbtu": _cell(ba, 63, c3, "Electricity"), "label": lab}
    return out


def build_template() -> tuple[dict, dict]:
    x_us, x_in, x_cn = greet.us_electricity(), greet.india_electricity(), china_electricity()
    ped = {"reliability": 3, "completeness": 2, "temporal": 2, "geographic": 4, "technological": 3}
    procs, info = [], {}

    def gas(r: dict, prov: dict) -> list[dict]:
        return [{"flow_id": f, "direction": "output", "amount": round(r[g], nd), "unit": "kg", "pedigree": ped,
                 "provenance": prov}
                for f, g, nd in (("co2-fossil-air", "co2", 6), ("ch4-fossil-air", "ch4", 8), ("n2o-air", "n2o", 9))]

    a = assembly()
    r = _rebase(a["greet"], a["elec_in_mmbtu"], x_us, x_in)
    kwh = a["elec_in_mmbtu"] * greet.KWH_PER_MMBTU
    info["vehicle-assembly"] = {**r, "ghg_greet_us": a["greet"]["ghg"] / 1000, "elec_kwh": kwh}
    procs.append({
        "id": "vehicle-assembly-greet-in-2023",
        "name": "Car assembly (paint, painting, HVAC & lighting, heating, material handling, welding, compressed air), "
                "GREET 2025 re-run with Indian electricity",
        "reference_flow_id": "vehicle-assembly", "reference_amount": 1, "reference_unit": "item",
        "state_code": "IN", "year": 2023, "tech_route": "GREET unit-process fallback (A-M-21)", "gapfill_level": 4,
        "exchanges": gas(r, {"source_id": SOURCE_ID, "table_ref": "GREET2 Vehi_ADR summary cols 1-7; electricity row 77",
                             "quoted_span": f"GREET (US) {a['greet']['ghg'] / 1000:.0f} kg CO2e/vehicle; {kwh:.0f} kWh "
                                            f"re-based to India {x_in['ef_kg_kwh']:.3f} kg CO2/kWh"})})
    for flow, c in cells().items():
        r = _rebase(c["greet"], c["elec_in_mmbtu"], x_us, x_cn)
        kwh = c["elec_in_mmbtu"] * greet.KWH_PER_MMBTU
        info[flow] = {**r, "ghg_greet_us": c["greet"]["ghg"] / 1000, "elec_kwh": kwh}
        kind = flow.rsplit("-", 1)[1].upper()
        procs.append({
            "id": f"{flow}-greet-cn-2023", "name": f"Li-ion cell production and pack assembly, {kind}, China grid "
                                                   "(GREET 2025 Battery_Assembly)",
            "reference_flow_id": flow, "reference_amount": 1, "reference_unit": "kWh",
            "state_code": "RoW", "year": 2023, "tech_route": "GREET proxy, China electricity (A-M-20)",
            "gapfill_level": 4,
            "exchanges": gas(r, {"source_id": SOURCE_ID,
                                 "table_ref": f"GREET2 Battery_Assembly '{c['label']}'; China grid rows 17-35 col 3",
                                 "quoted_span": f"GREET (US grid) {c['greet']['ghg'] / 1000:.2f} kg CO2e/kWh; "
                                                f"{kwh:.1f} kWh electricity per kWh re-based to GREET China grid "
                                                f"{x_cn['ghg'] / 1000 / greet.KWH_PER_MMBTU:.3f} kg CO2e/kWh"})})
    flows = [{"id": "vehicle-assembly", "name": "Vehicle assembly (one car)", "kind": "technosphere", "unit": "item"},
             {"id": "li-ion-cells-bev", "name": "Li-ion cell manufacturing, BEV (per kWh)", "kind": "technosphere",
              "unit": "kWh"},
             {"id": "li-ion-cells-hev", "name": "Li-ion cell manufacturing, HEV (per kWh)", "kind": "technosphere",
              "unit": "kWh"},
             {"id": "co2-fossil-air", "name": "Carbon dioxide, fossil", "kind": "elementary", "unit": "kg",
              "category": "air/unspecified"},
             {"id": "ch4-fossil-air", "name": "Methane, fossil", "kind": "elementary", "unit": "kg",
              "category": "air/unspecified"},
             {"id": "n2o-air", "name": "Dinitrogen monoxide", "kind": "elementary", "unit": "kg",
              "category": "air/unspecified"}]
    template = {"template_version": "1.0", "submitter": "etl:ingestion.etl.manufacturing",
                "sources": [{"id": SOURCE_ID, "title": "R&D GREET 2025 Rev1 (GREET1 and GREET2 Excel models)",
                             "publisher": "Argonne National Laboratory", "year": 2025, "tier": 3,
                             "licence": "GREET-public", "url": "https://greet.anl.gov", "sha256": greet.ZIP_SHA256,
                             "notes": "Tier-3 international proxy (gap-filling level 4)"}],
                "flows": flows, "processes": procs}
    return template, info


def main() -> int:
    from integration.validate import check_process_payload

    t, info = build_template()
    bad = [c for c in check_process_payload(t) if not c["passed"]]
    if bad:
        print(bad)
        return 1
    for k, r in info.items():
        unit = "vehicle" if k == "vehicle-assembly" else "kWh"
        print(f"{k:18s} GREET (US) {r['ghg_greet_us']:8.2f}  re-run {r['ghg']:8.2f} kg CO2e/{unit}  "
              f"({r['elec_kwh']:.0f} kWh electricity/{unit})")
    OUT.write_text(json.dumps(t, indent=2) + "\n")
    print(f"-> {OUT.relative_to(ROOT)}: {len(t['processes'])} processes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
