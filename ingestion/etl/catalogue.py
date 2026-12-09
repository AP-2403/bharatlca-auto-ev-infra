"""Material catalogue: one production process for every BOM material flow (Round 1 PDF Table 4 scope, §5 gap-filling).

Every material_flow_id used in data/templates/vehicles/*.json gets exactly one producer, so a vehicle BOM can be
solved as  sum(mass x material process).  Three groups:

1. Made in India, Table 4 'Full' scope: Indian upstream where we have it + GREET 2025 stages re-run with Indian
   electricity (gap-filling level 4, same method as ingestion/etl/greet.py):
     steel              = Indian crude steel, BF-BOF (MoS 2024, A-M-03) x GREET loss factors
                          + GREET hot rolling / skin mill / cold rolling / galvanizing / stamping      (A-M-12)
     aluminium-wrought  = Indian primary / secondary ingot (CCTS + LSE) x GREET ingot ratio
                          + GREET forming incl. remelt; automotive sheet and extrusion by GREET Car mass (A-M-13)
     aluminium-cast     = Indian ingot x 1.045 + GREET die casting stage                               (A-M-13)
     plastic-average    = GREET 16-resin automotive mix, each resin + converting re-run                (A-M-14)
     copper             = copper wire re-run (ingestion/etl/greet.py, A-M-11) used for copper/brass     (A-M-15)
     adhesives          = average plastic (GREET's own factor for adhesives)                          (A-M-19)
   (glass-automotive, rubber, plastic-pp are already produced by greet_materials_in_2023.json.)
   Stamping is inside 'steel' (GREET stamping stage); welding, painting and assembly are vehicle processes (next step).

2. Imported materials: battery-cell materials (A-V-09: cells are imported) and magnesium (A-M-19). GREET 2025
   values as published, NOT re-run with Indian electricity, because they are not made in India (A-M-16).
   Table 4 'Representative' (battery materials) and 'Framework' (Mg) scope.

3. Other materials (stainless, cast iron, Zn, Ni, PGM, Au, NdFeB, GFRP, CFRP, 12 V lead-acid, fluids):
   GREET 2025 values as published, flagged (pedigree geographic 5) (A-M-17). Their share of each vehicle's material
   GHG is reported by main() and must stay under the PDF cut-off limit (each < 1 %, total < 5 %) for this
   simplification to be acceptable; otherwise they move to group 1.
   'other' (GREET 'Others', no material data) is cut off (A-M-18); its mass share is checked the same way.

Assumptions register:
  A-M-12  Car steel = GREET 'Final Average Stamped Steel' route mix (hot rolled 21.1 %, cold rolled 19.1 %,
          galvanized 59.8 %) with GREET loss factors; crude steel from Indian BF-BOF only (no recycled-content
          credit; scrap-EAF is a CS-C switch).
  A-M-13  Aluminium: GREET automotive primary / secondary / new-scrap shares and ingot ratios; new scrap enters
          burden-free (GREET convention, = A-M-08). Indian primary ingot replaces GREET primary ingot; GREET forming
          and casting stages re-run with Indian electricity. Wrought = GREET sheet : extrusion mass ratio in the Car BOM.
  A-M-14  'Average plastic' = GREET2 Vehi_Plastics 16-resin automotive mix; each resin's polymerisation and
          converting electricity re-based to India (A-M-09 boundary).
  A-M-15  GREET 'copper/brass' modelled as copper wire (sulfide route, smelted and drawn in India).
  A-M-16  Imported cell materials keep GREET (US-energy) values: LFP = hydrothermal route (the higher GREET route,
          conservative; solid state 4.41 vs 9.14 kg CO2e/kg); NMC622/811 co-precipitation; graphite = GREET
          default; electrolyte = LiPF6 / EC / DMC by GREET pack composition; electronics = GREET 'BMS'.
          Origin-country energy (e.g. China) is an N6 refinement.
  A-M-17  Minor materials keep GREET (US-energy) values; GREET 'average' recycled shares (Mg, Ni);
          PGM = platinum (GREET has no Pd/Rh factor); fluids and adhesives = GREET Vehi_Fluids production;
          12 V battery = GREET lead-acid battery (materials only). Magnesium's SF6 (casting cover gas) and
          HFC-134a (electrolysis) are carried as SF6-equivalent mass (as A-M-06 does for PFC).
  A-M-18  'other' has no material identity in GREET -> cut off; its mass share must stay < 1 % per vehicle.
  A-M-19  Adhesives/sealants = average plastic (GREET 2025 uses the average-plastic factor for adhesives; checked),
          so they follow the Indian re-run of plastic-average. Magnesium is imported (India has no primary Mg
          smelting) and is grouped with the imported materials (A-M-16).

Run:  python -m ingestion.etl.catalogue      -> data/templates/material_catalogue_in_2023.json
"""
from __future__ import annotations

import json

from ingestion.etl import greet, greet_car
from ingestion.etl.greet import (
    G2,
    ROOT,
    SHORT_TON_KG,
    SOURCE_ID,
    GreetFormatError,
    _cell,
    _emissions,
    _find_row,
    _sheet,
)

OUT = ROOT / "data" / "templates" / "material_catalogue_in_2023.json"
TEMPLATES = ROOT / "data" / "templates"
GAS = ("co2", "ch4", "n2o", "ghg")
LB_PER_TON = 2000.0
PROVIDERS = {"steel-crude": "steel-crude-bf-bof-in-2023", "aluminium-primary-ingot": "aluminium-primary-in-2023",
             "aluminium-secondary-ingot": "aluminium-secondary-in-2023", "copper-wire": "copper-wire-greet-in-2023",
             "plastic-average": "plastic-average-greet-in-2023"}
CUT_OFF = {"other"}
CUTOFF_EACH, CUTOFF_TOTAL = 0.01, 0.05          # Round 1 PDF Table 4 cut-off rule

STEEL_STAGES = {   # name -> (summary 4.1 column, section-3 column, label)
    "hot-rolling": (3, 14, "Hot Rolling"), "skin-mill": (4, 16, "Skin Mill"), "cold-rolling": (5, 18, "Cold Rolling"),
    "galvanizing": (6, 20, "Galvanizing"), "stamping": (7, 22, "Stamping")}
AL_FORMS = {   # automotive wrought form -> W.Al columns
    "extrusion": {"ingot": 13, "share": 4, "scrap": 52, "primary": 40, "elec": 35,
                  "label": "Aluminum Extrusion (Automotive)", "greet_label": "aluminum extrusion (automotive)"},
    "sheet": {"ingot": 14, "share": 5, "scrap": 53, "primary": 41, "elec": 37,
              "label": "Aluminum Sheet (Automotive)", "greet_label": "aluminum sheet (automotive)"}}
AS_IS_MATSUM = {   # flow -> (GREET2 Mat_Sum column header, group, name)
    "cathode-lfp": ("LFP: Hydrothermal", "imported", "LFP cathode active material (hydrothermal)"),
    "cathode-nmc622": ("NMC(622): Coprecipitation", "imported", "NMC622 cathode active material"),
    "cathode-nmc811": ("NMC(811): Coprecipitation", "imported", "NMC811 cathode active material"),
    "graphite": ("Graphite", "imported", "Graphite, battery anode grade"),
    "electronics-board": ("BMS", "imported", "Battery electronics (BMS)"),
    "steel-stainless": ("Stainless Steel", "minor", "Stainless steel"),
    "cast-iron": ("Final Iron Product Mix", "minor", "Cast iron"),
    "zinc": ("Zinc", "minor", "Zinc"),
    "magnesium": ("Average Magnesium", "imported", "Magnesium (GREET average recycled share)"),
    "nickel": ("Average Nickel", "minor", "Nickel (GREET average recycled share)"),
    "pgm": ("Platinum", "minor", "Platinum-group metals (as platinum)"),
    "gold": ("Gold", "minor", "Gold"),
    "ndfeb-magnet": ("Nd(Dy)FeB magnet", "minor", "NdFeB permanent magnet"),
    "gfrp": ("Glass Fiber Composite Plastic", "minor", "Glass-fibre reinforced plastic"),
    "cfrp": ("Carbon Fiber Composite Plastic for General Use", "minor", "Carbon-fibre reinforced plastic"),
}
ELECTROLYTE = {"electrolyte: lipf6": "LiPF6", "electrolyte: ethylene carbonate": "Ethylene Carbonate",
               "electrolyte: dimethyl carbonate": "Dimethyl Carbonate"}
FLUID_COLS = {"engine-oil": (1, "Engine Oil"), "power-steering-fluid": (3, "Power Steering Fluid"),
              "brake-fluid": (5, "Brake Fluid"), "transmission-fluid": (7, "Transmission Fluid"),
              "coolant": (9, "Powertrain Coolant"), "washer-fluid": (11, "Windshield Fluid")}
ADHESIVES_COL = 13


def _combine(parts: list[tuple[float, dict]]) -> dict[str, float]:
    keys = [g for g in (*GAS, "cf4", "c2f6") if all(g in e for _, e in parts)]
    return {g: sum(w * e[g] for w, e in parts) for g in keys}


# ---------------------------------------------------------------- group 1: re-run with Indian electricity
def steel() -> dict:
    """Per short ton of average stamped car steel: crude-steel input (t/t), GREET downstream emissions and electricity."""
    st = _sheet(G2, "Steel")
    hdr = st[131]
    if "Steel Production" not in str(hdr[2]) or "Final Average Stamped" not in str(hdr[20]):
        raise GreetFormatError("Steel: summary 4.1 columns moved")
    for cs, ce, lab in STEEL_STAGES.values():
        if lab not in str(hdr[cs]) or lab not in str(st[72][ce]):
            raise GreetFormatError(f"Steel: {lab} columns moved")
    if [str(st[4][c]) for c in range(3)] != ["Hot Rolled", "Cold Rolled", "Galvanized Rolled"]:
        raise GreetFormatError("Steel: rolled-steel shares moved")
    s_hr, s_cr, s_gv = (_cell(st, 6, c) for c in range(3))
    if [str(st[8][c]) for c in range(1, 6)] != ["Hot Rolling", "Skin Mill", "Cold Rolling", "Galvanizing", "Stamping"]:
        raise GreetFormatError("Steel: loss-factor header moved")
    l_hr, l_sk, l_cr, l_gv, l_st = (_cell(st, 10, c, "Virgin Stamped Steel") for c in range(1, 6))
    routes = (
        (s_hr, {"crude": l_hr * l_sk * l_st, "hot-rolling": l_sk * l_st, "skin-mill": l_st, "stamping": 1.0}),
        (s_cr, {"crude": l_hr * l_cr * l_st, "hot-rolling": l_cr * l_st, "cold-rolling": l_st, "stamping": 1.0}),
        (s_gv, {"crude": l_hr * l_cr * l_gv * l_st, "hot-rolling": l_cr * l_gv * l_st, "cold-rolling": l_gv * l_st,
                "galvanizing": l_st, "stamping": 1.0}))
    mult: dict[str, float] = {}
    for share, m in routes:
        for k, v in m.items():
            mult[k] = mult.get(k, 0.0) + share * v
    stage = {k: _emissions(st, 141, cs) for k, (cs, _, _) in STEEL_STAGES.items()}
    crude_us, final = _emissions(st, 141, 2), _emissions(st, 141, 20)
    rebuilt = mult["crude"] * crude_us["ghg"] + sum(mult[k] * stage[k]["ghg"] for k in stage)
    if abs(rebuilt / final["ghg"] - 1) > 1e-4:
        raise GreetFormatError(f"Steel: rebuilt stamped steel {rebuilt:.0f} != GREET {final['ghg']:.0f} g/ton")
    down = _combine([(mult[k], stage[k]) for k in stage])
    elec = sum(mult[k] * _cell(st, 92, ce, "Electricity") for k, (_, ce, _) in STEEL_STAGES.items())
    return {"crude_per_t": mult["crude"], "greet": down, "elec_in_mmbtu": elec, "greet_us_ghg": final["ghg"],
            "shares": {"hot-rolled": s_hr, "cold-rolled": s_cr, "galvanized": s_gv}}


GWP_PFC = {"cf4": 7380.0, "c2f6": 12400.0}       # IPCC AR6, = db/seed/cf_ipcc_ar6_gwp100.csv


def _emissions_al(rows: list[list], start: int, col: int, stage: bool = False) -> dict[str, float]:
    """Like greet._emissions, but the GHG total also holds PFCs (CF4, C2F6) in the aluminium sheets.

    stage=True: a forming / casting stage; its small PFC (from intermediate materials) is carried as is, but must
    stay below 2 % of the stage GHG (smelting PFCs belong to the ingot, which comes from Indian data)."""
    out = {}
    for key, lab in (("co2", "CO2 (VOC, CO, CO2)"), ("ch4", "CH4"), ("n2o", "N2O"), ("cf4", "CF4"),
                     ("c2f6", "C2F6"), ("ghg", "GHGs")):
        out[key] = _cell(rows, _find_row(rows, lab, start), col)
    pfc = sum(GWP_PFC[k] * out[k] for k in GWP_PFC)
    rebuilt = out["co2"] + greet.GWP_CH4 * out["ch4"] + greet.GWP_N2O * out["n2o"] + pfc
    if abs(rebuilt / out["ghg"] - 1) > 0.002:
        raise GreetFormatError(f"GHG {out['ghg']:.0f} != CO2v + CH4 + N2O + PFC {rebuilt:.0f} (col {col})")
    if stage and pfc > 0.02 * out["ghg"]:
        raise GreetFormatError(f"aluminium stage col {col} carries PFC ({pfc:.0f} g CO2e/ton)")
    return out


def _al_shares(wa: list[list], col: int) -> dict[str, float]:
    out = {}
    for r, k in ((179, "primary"), (180, "secondary"), (181, "scrap")):
        if k not in str(wa[r - 1][0]).lower():
            raise GreetFormatError(f"W.Al row {r}: expected {k}")
        out[k] = _cell(wa, r, col)
    return out


def wrought_split() -> dict[str, float]:
    """Mass share of automotive sheet vs extrusion in the GREET Car glider (ICEV + HEV + EV)."""
    tot = {f: sum(greet_car.label_masses(p).get(d["greet_label"], 0.0) for p in greet_car.COLS)
           for f, d in AL_FORMS.items()}
    s = sum(tot.values())
    return {f: v / s for f, v in tot.items()}


def aluminium() -> dict[str, dict]:
    """Wrought and cast aluminium per short ton: Indian ingot inputs (t/t) + GREET forming/casting stage."""
    wa, ca, ms = _sheet(G2, "W.Al"), _sheet(G2, "C.Al"), _sheet(G2, "Mat_Sum")
    if "NA production: Primary" not in str(wa[286][37]) or "NA production: Scrap" not in str(wa[286][49]):
        raise GreetFormatError("W.Al: summary 4.2 groups moved")
    if "Cradle-to-gate" not in str(wa[286][8]) or "Cast House" not in str(wa[287][13]):
        raise GreetFormatError("W.Al: NA primary-ingot cradle-to-gate column moved")
    ingot_us = _emissions_al(wa, 285, 13)
    split, parts, elec = wrought_split(), [], 0.0
    prim = sec = 0.0
    forms = {}
    for f, d in AL_FORMS.items():
        if d["label"] not in str(wa[5][d["ingot"]]) or d["label"] not in str(wa[177][d["share"]]) \
                or d["label"] not in str(wa[287][d["scrap"]]) or d["label"] not in str(wa[287][d["primary"]]):
            raise GreetFormatError(f"W.Al: {d['label']} columns moved")
        if "Automotive" not in str(wa[194][d["elec"]]):
            raise GreetFormatError(f"W.Al: {f} forming stage column moved")
        r = _cell(wa, 12, d["ingot"], "Al ingot")
        stage = _emissions_al(wa, 285, d["scrap"], stage=True)  # new-scrap pathway = forming stage alone
        primary_us = _emissions_al(wa, 285, d["primary"])
        if abs((r * ingot_us["ghg"] + stage["ghg"]) / primary_us["ghg"] - 1) > 1e-3:
            raise GreetFormatError(f"W.Al: {f} primary != ingot ratio x ingot + forming stage")
        sh = _al_shares(wa, d["share"])
        w = split[f]
        prim += w * r * sh["primary"]
        sec += w * r * sh["secondary"]
        parts.append((w, stage))
        elec += w * _cell(wa, 218, d["elec"], "Electricity")
        forms[f] = {"weight": w, "ingot_ratio": r, **sh}
    avg_us = {"extrusion": "Average Aluminum Extrusion (Automotive)", "sheet": "Average Aluminum Sheet (Automotive)"}
    wrought = {"primary_per_t": prim, "secondary_per_t": sec, "greet": _combine(parts), "elec_in_mmbtu": elec,
               "forms": forms, "greet_us_ghg": sum(split[f] * _matsum_ghg(h) for f, h in avg_us.items())}

    # cast: stage = cast-from-primary - ratio x primary ingot (cross-checked with the secondary route)
    if "Cast aluminum production" not in str(ca[279][37]) or "From primary" not in str(ca[281][37]) \
            or "From secondary" not in str(ca[281][38]) or "Secondary Remelt" not in str(ca[280][33]):
        raise GreetFormatError("C.Al: summary 4.2 columns moved")
    if "Cast aluminum" not in str(ca[187][29]):
        raise GreetFormatError("C.Al: casting stage column moved")
    r = _cell(ca, 13, 10, "Al ingot")
    from_p, from_s = _emissions_al(ca, 279, 37), _emissions_al(ca, 279, 38)
    ing_p, ing_s = _emissions_al(ca, 279, 13), _emissions_al(ca, 279, 33)
    stage = {g: from_p[g] - r * ing_p[g] for g in (*GAS, *GWP_PFC)}
    if sum(abs(stage[k]) * GWP_PFC[k] for k in GWP_PFC) > 0.02 * stage["ghg"]:
        raise GreetFormatError("C.Al: casting stage carries smelter PFC")
    for k in GWP_PFC:
        stage[k] = max(stage[k], 0.0)
    if abs((from_s["ghg"] - r * ing_s["ghg"]) / stage["ghg"] - 1) > 1e-3:
        raise GreetFormatError("C.Al: casting stage differs between primary and secondary routes")
    if "Cast Aluminum" not in str(ms[11][0]):
        raise GreetFormatError("Mat_Sum: cast aluminium shares moved")
    p, s = _cell(ms, 12, 1), _cell(ms, 12, 2)
    cast = {"primary_per_t": r * p, "secondary_per_t": r * s, "greet": stage,
            "elec_in_mmbtu": _cell(ca, 212, 29, "Electricity"), "forms": {"cast": {"ingot_ratio": r, "primary": p, "secondary": s}},
            "greet_us_ghg": _matsum_ghg("Average Cast Aluminum")}
    return {"aluminium-wrought": wrought, "aluminium-cast": cast}


def plastic_average() -> dict:
    vp = _sheet(G2, "Vehi_Plastics")
    names = [str(vp[4][c]) for c in range(16)]
    if names != list(greet.RESINS):
        raise GreetFormatError(f"Vehi_Plastics: resin list changed: {names}")
    if "Final Average Plastic" not in str(vp[102][69]):
        raise GreetFormatError("Vehi_Plastics: average plastic column moved")
    shares = [_cell(vp, 6, c) for c in range(16)]
    finals = [_emissions(vp, 101, 37 + 2 * i) for i in range(16)]
    avg = _emissions(vp, 101, 69)
    rebuilt = sum(s * f["ghg"] for s, f in zip(shares, finals))
    if abs(rebuilt / avg["ghg"] - 1) > 1e-6:
        raise GreetFormatError("Vehi_Plastics: average plastic != share-weighted resins")
    return {"greet": avg, "elec_in_mmbtu": sum(s * greet.plastic_elec(n) for s, n in zip(shares, names)),
            "mix": dict(zip(names, shares))}


# ---------------------------------------------------------------- groups 2 and 3: GREET as published
GWP_SF6, GWP_HFC134A = 25200.0, 1530.0          # IPCC AR6, = db/seed/cf_ipcc_ar6_gwp100.csv


def _magnesium_fgas_check() -> None:
    """GREET virgin Mg: GHG - (CO2v, CH4, N2O) must equal casting SF6 + electrolysis HFC-134a at AR6 GWPs."""
    mg = _sheet(G2, "Magnesium")
    if "SF6" not in str(mg[53][0]) or "HFC-134a" not in str(mg[54][0]) or "Virgin Magnesium" not in str(mg[66][6]):
        raise GreetFormatError("Magnesium: F-gas rows or virgin column moved")
    e = {k: _cell(mg, _find_row(mg, lab, 76), 6) for k, lab in
         (("co2", "CO2 (VOC, CO, CO2)"), ("ch4", "CH4"), ("n2o", "N2O"), ("ghg", "GHGs"))}
    rem = e["ghg"] - e["co2"] - greet.GWP_CH4 * e["ch4"] - greet.GWP_N2O * e["n2o"]
    fgas = GWP_SF6 * _cell(mg, 54, 10) + GWP_HFC134A * _cell(mg, 55, 4)
    if abs(rem / fgas - 1) > 0.01:
        raise GreetFormatError(f"Magnesium: non-CO2/CH4/N2O GHG {rem:.0f} != SF6 + HFC-134a {fgas:.0f} g/ton")


def _matsum_ghg(header: str) -> float:
    """GREET total GHG (g CO2e per short ton) of a Mat_Sum column, for comparison only (may include PFC / SF6)."""
    ms = _sheet(G2, "Mat_Sum")
    cols = [c for c, x in enumerate(ms[43]) if str(x).strip() == header]
    if len(cols) != 1:
        raise GreetFormatError(f"Mat_Sum: {len(cols)} columns named {header!r}")
    return _cell(ms, _find_row(ms, "GHGs", 52), cols[0]) * LB_PER_TON


def _matsum(header: str, f_gas: bool = False) -> dict[str, float]:
    """g per short ton (Mat_Sum is per lb). f_gas=True: the GHG remainder (SF6, HFC) is carried as SF6-equivalent."""
    ms = _sheet(G2, "Mat_Sum")
    cols = [c for c, x in enumerate(ms[43]) if str(x).strip() == header]
    if len(cols) != 1:
        raise GreetFormatError(f"Mat_Sum: {len(cols)} columns named {header!r}")
    if not f_gas:
        return {g: v * LB_PER_TON for g, v in _emissions(ms, 52, cols[0]).items()}
    _magnesium_fgas_check()
    out = {k: _cell(ms, _find_row(ms, lab, 52), cols[0]) * LB_PER_TON for k, lab in
           (("co2", "CO2 (VOC, CO, CO2)"), ("ch4", "CH4"), ("n2o", "N2O"), ("ghg", "GHGs"))}
    rem = out["ghg"] - out["co2"] - greet.GWP_CH4 * out["ch4"] - greet.GWP_N2O * out["n2o"]
    if rem <= 0:
        raise GreetFormatError(f"Mat_Sum {header!r}: no F-gas remainder")
    out["sf6"] = rem / GWP_SF6
    return out


def as_published() -> dict[str, dict]:
    """{flow: {'greet': g per short ton, 'group', 'name', 'locator'}} for groups 2 and 3."""
    out = {}
    for flow, (hdr, group, name) in AS_IS_MATSUM.items():
        out[flow] = {"greet": _matsum(hdr, f_gas=(flow == "magnesium")), "group": group, "name": name,
                     "locator": f"GREET2 Mat_Sum column '{hdr}' (per lb)"}
    comp = greet_car.pack("LFP", "EV", by_label=True)["composition"]
    w = {lab: comp[lab] for lab in ELECTROLYTE}
    tot = sum(w.values())
    out["electrolyte"] = {"greet": _combine([(w[lab] / tot, _matsum(h)) for lab, h in ELECTROLYTE.items()]),
                          "group": "imported", "name": "Electrolyte (LiPF6 in EC/DMC)",
                          "locator": "GREET2 Mat_Sum LiPF6 / Ethylene Carbonate / Dimethyl Carbonate, weighted by "
                                     "GREET2 Car LFP pack composition rows 316-335"}
    vf = _sheet(G2, "Vehi_Fluids")
    for flow, (col, lab) in FLUID_COLS.items():
        if lab not in str(vf[68][col]) or "Production" not in str(vf[69][col]):
            raise GreetFormatError(f"Vehi_Fluids: {lab} production column moved")
        out[flow] = {"greet": {g: v * LB_PER_TON for g, v in _emissions(vf, 70, col).items()}, "group": "minor",
                     "name": f"{lab}, production", "locator": f"GREET2 Vehi_Fluids summary '{lab}: Production' (per lb)"}
    if "Adhesives" not in str(vf[68][ADHESIVES_COL]):
        raise GreetFormatError("Vehi_Fluids: adhesives column moved")
    if abs(_emissions(vf, 70, ADHESIVES_COL)["ghg"] * LB_PER_TON / _matsum("Average Plastic")["ghg"] - 1) > 1e-6:
        raise GreetFormatError("Vehi_Fluids: adhesives are no longer GREET average plastic (A-M-19)")
    bs = _sheet(G2, "Battery_Sum")
    if "Lead-Acid Battery" not in str(bs[91][0]) or "ICEV: Conventional" not in str(bs[92][1]):
        raise GreetFormatError("Battery_Sum: lead-acid block moved")
    lb = sum(_cell(bs, r, 1) for r in range(95, 101))
    out["battery-lead-acid"] = {"greet": {g: v / lb * LB_PER_TON for g, v in _emissions(bs, 108, 1).items()},
                                "group": "minor", "name": "12 V lead-acid battery (materials)",
                                "locator": f"GREET2 Battery_Sum 2.1 Lead-Acid, ICEV, per vehicle / {lb:.1f} lb"}
    return out


# ---------------------------------------------------------------- template
def build_template() -> tuple[dict, dict]:
    x_us, x_in = greet.us_electricity(), greet.india_electricity()
    ped_rerun = {"reliability": 3, "completeness": 2, "temporal": 2, "geographic": 4, "technological": 3}
    ped_asis = {"reliability": 3, "completeness": 2, "temporal": 2, "geographic": 5, "technological": 3}
    # yield and mapping factors from GREET (US) applied to an Indian input: geographic 3 at best (A-INT-05)
    ped_link = {"reliability": 2, "completeness": 2, "temporal": 2, "geographic": 3, "technological": 2}
    procs, info = [], {}

    def gas_exchanges(r: dict, ped: dict, prov: dict) -> list[dict]:
        return [{"flow_id": f, "direction": "output", "amount": round(r[g], nd), "unit": "kg", "pedigree": ped,
                 "provenance": prov}
                for f, g, nd in (("co2-fossil-air", "co2", 6), ("ch4-fossil-air", "ch4", 8), ("n2o-air", "n2o", 9),
                                 ("cf4-air", "cf4", 10), ("c2f6-air", "c2f6", 10), ("sf6-air", "sf6", 10))
                if g in r and round(r[g], nd)]

    def link(flow: str, kg: float, ped: dict, span: str, table_ref: str, source_id: str = SOURCE_ID) -> dict:
        return {"flow_id": flow, "direction": "input", "amount": round(kg, 6), "unit": "kg",
                "provider_process_id": PROVIDERS[flow], "pedigree": ped,
                "provenance": {"source_id": source_id, "table_ref": table_ref, "quoted_span": span}}

    def proc(pid: str, flow: str, name: str, route: str, ex: list[dict], level: int = 4) -> None:
        procs.append({"id": pid, "name": name, "reference_flow_id": flow, "reference_amount": 1,
                      "reference_unit": "kg", "state_code": "IN", "year": 2023, "tech_route": route,
                      "gapfill_level": level, "exchanges": ex})

    def rerun_span(r: dict, what: str) -> str:
        return (f"{what}: GREET (US) {r['ghg_greet_us']:.3f} kg CO2e/kg; {r['elec_kwh_per_kg']:.2f} kWh/kg re-based "
                f"to India {x_in['ef_kg_kwh']:.3f} kg CO2/kWh (CEA v22 FY {greet.EF_IN_FY})")

    # steel
    s = steel()
    r = greet.rerun(s, x_us, x_in)
    crude = s["crude_per_t"]
    info["steel"] = {**r, "crude_per_kg": crude, "group": "india", "ghg_greet_us": s["greet_us_ghg"] / 1000 / SHORT_TON_KG}
    proc("steel-automotive-in-2023", "steel", "Steel, automotive stamped sheet (BF-BOF crude, India; GREET finishing "
         "re-run)", "BF-BOF + hot/cold rolling, galvanizing, stamping", [
             link("steel-crude", crude, ped_link,
                  f"A-M-12: {crude:.4f} t crude steel per t stamped steel (GREET loss factors, route mix "
                  f"HR {s['shares']['hot-rolled']:.3f} / CR {s['shares']['cold-rolled']:.3f} / "
                  f"galv {s['shares']['galvanized']:.3f})",
                  "GREET2 Steel rows 5-10 (route shares, loss factors)"),
             *gas_exchanges(r, ped_rerun, {"source_id": SOURCE_ID,
                                           "table_ref": "GREET2 Steel summary 4.1 cols 3-7; electricity row 92",
                                           "quoted_span": rerun_span(r, "finishing stages")})])

    # aluminium
    for flow, a in aluminium().items():
        r = greet.rerun(a, x_us, x_in)
        for k, gwp in GWP_PFC.items():                 # PFC is not electricity-related: carried unchanged
            r[k] = a["greet"].get(k, 0.0) / 1000 / SHORT_TON_KG
            r["ghg"] += gwp * r[k]
        info[flow] = {**r, "primary_per_kg": a["primary_per_t"], "secondary_per_kg": a["secondary_per_t"],
                      "forms": a["forms"], "group": "india", "ghg_greet_us": a["greet_us_ghg"] / 1000 / SHORT_TON_KG}
        what = "forming incl. remelt (sheet/extrusion)" if flow == "aluminium-wrought" else "die casting"
        ref = ("GREET2 W.Al summary 4.2 'NA production: Scrap' cols 52-53; electricity row 218"
               if flow == "aluminium-wrought" else "GREET2 C.Al summary 4.2 cols 37/13 (stage by difference); row 212")
        forms = "; ".join(f"{k}: w {v.get('weight', 1):.3f}, ingot {v['ingot_ratio']:.4f} t/t, primary "
                          f"{v['primary']:.3f}, secondary {v['secondary']:.3f}" for k, v in a["forms"].items())
        ex = []
        if a["primary_per_t"]:
            ex.append(link("aluminium-primary-ingot", a["primary_per_t"], ped_link, f"A-M-13: {forms}",
                           "GREET2 W.Al rows 12, 179-181 / C.Al row 13, Mat_Sum row 12"))
        if a["secondary_per_t"]:
            ex.append(link("aluminium-secondary-ingot", a["secondary_per_t"], ped_link, f"A-M-13: {forms}",
                           "GREET2 W.Al rows 12, 179-181 / C.Al row 13, Mat_Sum row 12"))
        ex += gas_exchanges(r, ped_rerun, {"source_id": SOURCE_ID, "table_ref": ref, "quoted_span": rerun_span(r, what)})
        name = "Aluminium, wrought automotive (sheet + extrusion)" if flow == "aluminium-wrought" else "Aluminium, cast"
        proc(f"{flow}-in-2023", flow, f"{name}, Indian ingot + GREET stage re-run", "ingot + " + what, ex)

    # plastics, average
    pa = plastic_average()
    r = greet.rerun(pa, x_us, x_in)
    info["plastic-average"] = {**r, "group": "india"}
    proc("plastic-average-greet-in-2023", "plastic-average", "Plastics, automotive average (GREET 16-resin mix), "
         "GREET 2025 re-run with Indian electricity", "GREET proxy, Indian electricity",
         gas_exchanges(r, ped_rerun, {"source_id": SOURCE_ID,
                                      "table_ref": "GREET2 Vehi_Plastics 'Final Average Plastic Product' col 69; "
                                                   "resin shares row 6",
                                      "quoted_span": rerun_span(r, "resin + converting")}))

    # adhesives -> average plastic (GREET uses the average-plastic factor for adhesives; checked in as_published)
    info["adhesives"] = {"group": "india", "ghg_greet_us": pa["greet"]["ghg"] / 1000 / SHORT_TON_KG}
    proc("adhesives-in-2023", "adhesives", "Adhesives and sealants (as GREET average plastic, A-M-19)",
         "link to average plastic", [link("plastic-average", 1.0, ped_link,
                                          "A-M-19: GREET 2025 Vehi_Fluids adhesives = Mat_Sum 'Average Plastic'",
                                          "GREET2 Vehi_Fluids summary col 13; Mat_Sum 'Average Plastic'")])

    # copper / brass -> copper wire
    info["copper"] = {"group": "india", "ghg_greet_us": _matsum_ghg("Copper") / 1000 / SHORT_TON_KG}
    proc("copper-automotive-in-2023", "copper", "Copper / brass, automotive (as copper wire, A-M-15)",
         "link to copper wire", [link("copper-wire", 1.0, ped_link, "A-M-15: GREET 'copper/brass' = copper wire",
                                      "GREET2 Car material list; GREET2 Copper")])

    # groups 2 and 3
    for flow, m in as_published().items():
        r = greet.rerun({"greet": m["greet"], "elec_in_mmbtu": 0.0}, x_us, x_in)
        if "sf6" in m["greet"]:                        # A-M-17: Mg SF6 cover gas + HFC-134a as SF6-equivalent
            r["sf6"] = m["greet"]["sf6"] / 1000 / SHORT_TON_KG
            r["ghg"] += GWP_SF6 * r["sf6"]
        info[flow] = {**r, "group": m["group"]}
        why = "imported (A-V-09, A-M-16)" if m["group"] == "imported" else "minor material (A-M-17)"
        proc(f"{flow}-greet-us-2023", flow, f"{m['name']}, GREET 2025 as published ({why})",
             "GREET proxy, US energy, not re-run",
             gas_exchanges(r, ped_asis, {"source_id": SOURCE_ID, "table_ref": m["locator"],
                                         "quoted_span": f"GREET 2025 {r['ghg']:.3f} kg CO2e/kg, not re-run: {why}"}))

    names = {p["reference_flow_id"]: p["name"].split(",")[0] for p in procs}
    flows = [{"id": f, "name": n, "kind": "technosphere", "unit": "kg"} for f, n in sorted(names.items())]
    flows += [{"id": f, "name": f, "kind": "technosphere", "unit": "kg"} for f in sorted(PROVIDERS)]
    flows += [{"id": "other", "name": "Other materials (GREET 'Others'; cut off, A-M-18)", "kind": "technosphere",
               "unit": "kg"}]
    flows += [{"id": "co2-fossil-air", "name": "Carbon dioxide, fossil", "kind": "elementary", "unit": "kg",
               "category": "air/unspecified"},
              {"id": "ch4-fossil-air", "name": "Methane, fossil", "kind": "elementary", "unit": "kg",
               "category": "air/unspecified"},
              {"id": "n2o-air", "name": "Dinitrogen monoxide", "kind": "elementary", "unit": "kg",
               "category": "air/unspecified"},
              {"id": "cf4-air", "name": "Tetrafluoromethane (CF4)", "kind": "elementary", "unit": "kg",
               "category": "air/unspecified"},
              {"id": "c2f6-air", "name": "Hexafluoroethane (C2F6)", "kind": "elementary", "unit": "kg",
               "category": "air/unspecified"},
              {"id": "sf6-air", "name": "Sulphur hexafluoride (SF6)", "kind": "elementary", "unit": "kg",
               "category": "air/unspecified"}]
    template = {"template_version": "1.0", "submitter": "etl:ingestion.etl.catalogue",
                "sources": [{"id": SOURCE_ID, "title": "R&D GREET 2025 Rev1 (GREET1 and GREET2 Excel models)",
                             "publisher": "Argonne National Laboratory", "year": 2025, "tier": 3,
                             "licence": "GREET-public", "url": "https://greet.anl.gov", "sha256": greet.ZIP_SHA256,
                             "notes": "Tier-3 international proxy (gap-filling level 4)"}],
                "flows": flows, "processes": procs}
    return template, info


def upstream_templates() -> list[dict]:
    """Templates the catalogue links to (load these first)."""
    return [json.loads((TEMPLATES / n).read_text()) for n in
            ("steel_routes_mos2024.json", "aluminium_in_2023.json", "greet_materials_in_2023.json")]


def producers(templates: list[dict]) -> dict[str, str]:
    """{flow: process id} for the BOM material flows (one producer each; steel-crude etc. are not BOM flows)."""
    out: dict[str, list[str]] = {}
    for t in templates:
        for p in t["processes"]:
            out.setdefault(p["reference_flow_id"], []).append(p["id"])
    return {f: ps[0] for f, ps in out.items() if len(ps) == 1}


def vehicle_material_ghg(bom: list[dict], sysm, prod: dict[str, str]) -> dict[str, float]:
    """kg CO2e per material flow for one BOM (materials only; cut-off flows -> 0)."""
    per_kg: dict[str, float] = {}
    out: dict[str, float] = {}
    for ln in bom:
        f = ln["material_flow_id"]
        if f in CUT_OFF:
            out[f] = out.get(f, 0.0)
            continue
        if f not in per_kg:
            per_kg[f] = sysm.solve({prod[f]: 1}).score("gwp100")
        out[f] = out.get(f, 0.0) + ln["mass_kg"] * per_kg[f]
    return out


def main() -> int:
    from engine.from_templates import system_from_templates
    from integration.validate import check_process_payload

    t, info = build_template()
    up = upstream_templates()
    flows = {f["id"]: f["unit"] for x in up + [t] for f in x["flows"]}
    sources = {s["id"] for x in up + [t] for s in x["sources"]}
    procs = {p["id"] for x in up for p in x["processes"]}
    bad = [c for c in check_process_payload(t, flows, sources, procs) if not c["passed"]]
    if bad:
        print(bad)
        return 1
    sysm = system_from_templates(up + [t])
    prod = producers(up + [t])
    print(f"{'flow':22s} {'group':9s} {'GREET US':>9s} {'India':>9s}  kg CO2e/kg (GREET US = whole product as published)")
    for f in sorted(info, key=lambda k: (info[k]["group"], k)):
        v = sysm.solve({prod[f]: 1}).score("gwp100")
        print(f"{f:22s} {info[f]['group']:9s} {info[f]['ghg_greet_us']:9.3f} {v:9.3f}")
    ok = True
    for path in sorted((TEMPLATES / "vehicles").glob("*.json")):
        v = json.loads(path.read_text())
        missing = {ln["material_flow_id"] for ln in v["bom"]} - set(prod) - CUT_OFF
        if missing:
            print(f"{path.name}: no producer for {sorted(missing)}")
            ok = False
            continue
        g = vehicle_material_ghg(v["bom"], sysm, prod)
        tot = sum(g.values())
        mass = sum(ln["mass_kg"] for ln in v["bom"])
        minor = {f: x / tot for f, x in g.items() if info.get(f, {}).get("group") == "minor"}
        cut_mass = sum(ln["mass_kg"] for ln in v["bom"] if ln["material_flow_id"] in CUT_OFF) / mass
        big = {f: s for f, s in minor.items() if s >= CUTOFF_EACH}
        flag = "OK" if not big and sum(minor.values()) < CUTOFF_TOTAL and cut_mass < CUTOFF_EACH else "CHECK"
        print(f"{v['vehicle']['id']:22s} materials {tot:7.0f} kg CO2e ({tot / mass:.2f} /kg); GREET-as-published minor "
              f"{sum(minor.values()):.1%} (max {max(minor.values(), default=0):.1%}); cut-off mass {cut_mass:.2%}  {flag}"
              + (f"  >1 %: {', '.join(f'{k} {x:.1%}' for k, x in big.items())}" if big else ""))
    OUT.write_text(json.dumps(t, indent=2) + "\n")
    print(f"-> {OUT.relative_to(ROOT)}: {len(t['processes'])} processes")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
