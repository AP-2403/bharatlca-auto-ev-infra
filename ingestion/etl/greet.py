"""ETL connector: GREET 2025 Rev1 (Argonne) materials, RE-RUN WITH INDIAN ELECTRICITY (gap-filling level 4).

Round 1 PDF §5 gap-filling order: "... -> international proxy re-run with Indian energy -> ...";
Table 5: GREET is the tier-3 fallback for materials. Table 4 'Full' materials not covered by Indian data:
copper, PP, ABS, glass, rubber.

data/raw/greet/RD GREET2025_Rev1.zip  ->  extracted/GREET2_2025_Rev1.xlsm, extracted/GREET1_2025_Rev1.xlsm
(read as data with python-calamine; NO macros are executed).

Method, per material m (GREET units: per short ton of final product; energy in mmBtu):

    E_m    = sum over stages located in India of (final electricity of the stage, mmBtu / ton product)
    X'_m   = X_m - E_m * x_US + E_m * x_IN            for X in {CO2 (incl. VOC, CO carbon), CH4, N2O}

x_US: GREET's US-mix electricity emission per mmBtu, read from an all-electric stage (GREET2 Rubber,
'Injection Molding (PVC)', electricity share 1.0) and cross-checked with the Copper sheet US-mix block.
x_IN: CEA CO2 Baseline Database v22, national weighted average FY 2023-24 (CO2 only, A-M-10).
The GHG total is checked to equal CO2v + 29.8 CH4 + 273 N2O (GREET 2025 uses IPCC AR6, as we do).

Stages placed in India (A-M-09):
  glass, automotive    batch, melting, forming, annealing, tempering, laminating     (all)
  rubber, average      SBR resin + compression (89 %) / injection (11 %) moulding    (all)
  PP / ABS, final part resin production + converting mix of GREET2 Vehi_Plastics    (all)
  copper, wire         smelting & refining + wire drawing (sulfide route); ore mining and
                       beneficiation stay abroad (India smelts imported concentrate)

Assumptions register:
  A-M-09  Only the final electricity of the listed stages is re-based to India; upstream chemicals,
          fuels and process heat keep GREET (US) factors.
  A-M-10  Indian electricity = CEA v22 national weighted average FY 2023-24 (CO2, combustion only),
          consistent with the N1 grid layer (A-N1-01); upstream of Indian power is not added.
  A-M-11  Copper uses GREET's sulfide (pyrometallurgical) route, which matches Indian smelters.

Run:  python -m ingestion.etl.greet      -> data/templates/greet_materials_in_2023.json
"""
from __future__ import annotations

import json
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "greet"
ZIP = RAW / "RD GREET2025_Rev1.zip"
ZIP_SHA256 = "a584c6d74b07147195853576a62e49874f81cf80a69d45f3c7da01b3d723cebc"
G1 = RAW / "extracted" / "GREET1_2025_Rev1.xlsm"
G2 = RAW / "extracted" / "GREET2_2025_Rev1.xlsm"
OUT = ROOT / "data" / "templates" / "greet_materials_in_2023.json"
SOURCE_ID = "greet-2025-rev1"

SHORT_TON_KG = 907.18474
KWH_PER_MMBTU = 293.07107
GWP_CH4, GWP_N2O = 29.8, 273.0
EF_IN_FY = "2023-24"


class GreetFormatError(RuntimeError):
    pass


@cache
def _sheet(path: Path, name: str) -> list[list]:
    from python_calamine import CalamineWorkbook

    return CalamineWorkbook.from_path(str(path)).get_sheet_by_name(name).to_python()


def _cell(rows: list[list], r: int, c: int, label: str | None = None, label_col: int = 0) -> float:
    """1-based row r, 0-based column c; optional label check on the same row (or header) to catch layout drift."""
    if label is not None and label.lower() not in str(rows[r - 1][label_col]).lower():
        raise GreetFormatError(f"expected {label!r} at row {r} col {label_col}, found {rows[r - 1][label_col]!r}")
    v = rows[r - 1][c]
    if not isinstance(v, (int, float)):
        raise GreetFormatError(f"row {r} col {c}: not a number ({v!r})")
    return float(v)


def _find_row(rows: list[list], label: str, start: int, col: int = 0) -> int:
    for i in range(start - 1, len(rows)):
        if str(rows[i][col]).strip().lower() == label.lower():
            return i + 1
    raise GreetFormatError(f"row {label!r} not found after {start}")


def _emissions(rows: list[list], summary_start: int, col: int) -> dict[str, float]:
    """CO2v, CH4, N2O, GHG (g per short ton) from the first summary block after summary_start."""
    out = {}
    for key, lab in (("co2", "CO2 (VOC, CO, CO2)"), ("ch4", "CH4"), ("n2o", "N2O"), ("ghg", "GHGs")):
        out[key] = _cell(rows, _find_row(rows, lab, summary_start), col)
    rebuilt = out["co2"] + GWP_CH4 * out["ch4"] + GWP_N2O * out["n2o"]
    if abs(rebuilt / out["ghg"] - 1) > 0.002:
        raise GreetFormatError(f"GHG {out['ghg']:.0f} != CO2v + AR6 CH4/N2O {rebuilt:.0f}: GWP basis changed?")
    return out


def us_electricity() -> dict[str, float]:
    """g per mmBtu of US-mix electricity, from GREET2 Rubber 'Injection Molding (PVC)' (100 % electricity)."""
    r = _sheet(G2, "Rubber")
    if "Injection Molding" not in str(r[17][5]) or _cell(r, 27, 5, "Electricity") != 1.0:
        raise GreetFormatError("Rubber: injection moulding stage is not all-electric")
    e = _cell(r, 33, 5, "Electricity")
    em = _emissions(r, 62, 3)        # summary column 3 = Injection Molding (PVC) stage
    x = {k: v / e for k, v in em.items()}
    cu = _sheet(G2, "Copper")        # cross-check: US mix block (column 3 = 'US')
    if abs(_cell(cu, 48, 3, "CO2") / x["co2"] - 1) > 0.01:
        raise GreetFormatError("US electricity factor does not match the Copper sheet US-mix block")
    return x


def india_electricity() -> dict[str, float]:
    from ingestion.etl import cea_baseline

    n = cea_baseline.read_national()
    ef = float(n.loc[n["fy"] == EF_IN_FY, "ef_official"].item())      # t CO2 / MWh = kg / kWh
    return {"co2": ef * 1000 * KWH_PER_MMBTU, "ch4": 0.0, "n2o": 0.0, "ef_kg_kwh": ef}


RESINS = {   # GREET2 Vehi_Plastics resin -> (GREET1 Plastics resin-stage column, header token, converting-share row)
    "ABS": (1, "(ABS)", 25), "EPDM": (3, "EPDM", 26), "Liquid Epoxy": (None, None, None),
    "GPPS": (5, "(GPPS)", None), "HIPS": (7, "(HIPS)", None), "HDPE": (9, "(HDPE)", 27), "LDPE": (11, "(LDPE)", 28),
    "LLDPE": (13, "(LLDPE)", 29), "Nylon 6": (15, "Nylon 6 Resin", 30), "Nylon 66": (17, "Nylon 66", 31),
    "PC": (19, "(PC)", 32), "PET": (21, "(PET)", 33), "PP": (25, "(PP)", 34),
    "PUR Flexible Foam": (27, "Flexible", None), "PUR Rigid Foam": (29, "Rigid", None), "PVC": (31, "(PVC)", 35),
}


@cache
def _converting_cols() -> dict[int, int]:
    """GREET2 Vehi_Plastics converting column (row 22) -> GREET1 Plastics converting column (row 80), by label."""
    vp, p1 = _sheet(G2, "Vehi_Plastics"), _sheet(G1, "Plastics")
    g1 = {str(p1[79][c]).strip().lower(): c for c in range(1, 15) if p1[79][c]}
    out = {}
    for c in range(3, 12):
        lab = str(vp[21][c]).strip().lower()
        if lab not in g1:
            raise GreetFormatError(f"Vehi_Plastics converting {lab!r} not in GREET1 Plastics row 80")
        out[c] = g1[lab]
    return out


def plastic_elec(resin: str) -> float:
    """mmBtu electricity per short ton of final part: resin (polymerisation) stage x resin ratio + converting.

    Converting mix from GREET2 Vehi_Plastics rows 25-35; resin and converting electricity from GREET1 Plastics
    rows 101 and 195, resin ratio row 81 (A-M-09). Resins without a converting row (GPPS, HIPS, PUR foams,
    liquid epoxy) are used as produced; this is checked against the GREET2 summary (final = resin)."""
    col, token, conv_row = RESINS[resin]
    vp, p1 = _sheet(G2, "Vehi_Plastics"), _sheet(G1, "Plastics")
    if col is None:                                            # liquid epoxy: GREET2 Vehi_Plastics section 3
        if "Liquid Epoxy" not in str(vp[50][1]):
            raise GreetFormatError("Vehi_Plastics: liquid epoxy stage column moved")
        resin_e = _cell(vp, 70, 1, "Electricity")
    else:
        if token not in str(p1[85][col]):
            raise GreetFormatError(f"GREET1 Plastics row 86 col {col}: expected {token!r}, found {p1[85][col]!r}")
        resin_e = _cell(p1, 101, col, "Electricity")
    if conv_row is None:
        i = list(RESINS).index(resin)
        ghg_row = _find_row(vp, "GHGs", 102)
        if abs(_cell(vp, ghg_row, 37 + 2 * i) / _cell(vp, ghg_row, 1 + i) - 1) > 1e-6:
            raise GreetFormatError(f"Vehi_Plastics: {resin} final product is not the resin as produced")
        return resin_e
    if resin.lower() not in str(vp[conv_row - 1][0]).lower().replace("hpde", "hdpe"):
        raise GreetFormatError(f"Vehi_Plastics row {conv_row}: expected {resin}, found {vp[conv_row - 1][0]!r}")
    if abs(sum(_cell(vp, conv_row, c) for c in range(1, 12)) - 1) > 1e-6:
        raise GreetFormatError(f"Vehi_Plastics: {resin} converting shares do not sum to 1")
    e = 0.0
    for c2, c1 in _converting_cols().items():
        share = _cell(vp, conv_row, c2)
        if share:
            e += share * (_cell(p1, 81, c1) * resin_e + _cell(p1, 195, c1, "Electricity"))
    return e


def materials() -> dict[str, dict]:
    """{material: {'greet': emissions g/ton, 'elec_in_mmbtu': E_m, 'locator': str}}."""
    out = {}
    g = _sheet(G2, "Glass")
    if "Final Automotive Glass" not in str(g[68][9]):
        raise GreetFormatError("Glass: final automotive glass column moved")
    e_glass = sum(_cell(g, 32, c, "Electricity") for c in (3, 5, 7, 9, 11, 13))
    out["glass-automotive"] = {"greet": _emissions(g, 67, 9), "elec_in_mmbtu": e_glass,
                               "name": "Glass, automotive (flat, tempered/laminated)",
                               "locator": "GREET2 Glass: summary col 'Final Automotive Glass Product'; stage electricity row 32"}

    rb = _sheet(G2, "Rubber")
    if "Final Average Rubber" not in str(rb[62][8]):
        raise GreetFormatError("Rubber: final average column moved")
    sbr, comp, inj = (_cell(rb, 33, c, "Electricity") for c in (1, 3, 5))
    s_comp, s_inj = _cell(rb, 10, 0), _cell(rb, 10, 1)
    resin_inj = _cell(rb, 6, 1)
    e_rub = s_comp * (sbr + comp) + s_inj * (sbr * resin_inj + inj)
    out["rubber"] = {"greet": _emissions(rb, 62, 8), "elec_in_mmbtu": e_rub, "name": "Rubber (SBR), moulded, average",
                     "locator": "GREET2 Rubber: summary col 'Final Average Rubber Product'; rows 6, 10, 33"}

    vp = _sheet(G2, "Vehi_Plastics")
    for key, resin, row_g2, final_col, label in (
            ("pp", "PP", 34, 61, "Final PP Product"), ("abs", "ABS", 25, 37, "Final ABS Product")):
        if label not in str(vp[102][final_col]):
            raise GreetFormatError(f"Vehi_Plastics: {label} column moved")
        e = plastic_elec(resin)
        out[f"plastic-{key}"] = {"greet": _emissions(vp, 101, final_col), "elec_in_mmbtu": e,
                                 "name": f"{key.upper()} part, moulded/extruded (GREET converting mix)",
                                 "locator": f"GREET2 Vehi_Plastics '{label}: Combined'; shares row {row_g2}; "
                                            f"GREET1 Plastics resin electricity row 101, converting rows 81/195"}

    cu = _sheet(G2, "Copper")
    if "Sulfidic" not in str(cu[155][1]) or "Final Copper Product" not in str(cu[156][7]):
        raise GreetFormatError("Copper: summary layout moved")
    e_cu = _cell(cu, 125, 5, "Electricity") + _cell(cu, 125, 9, "Electricity")      # smelting/refining + wire drawing
    out["copper-wire"] = {"greet": _emissions(cu, 155, 7), "elec_in_mmbtu": e_cu,
                          "name": "Copper wire, sulfide route, concentrate imported, smelted & drawn in India",
                          "locator": "GREET2 Copper: summary col 'Final Copper Product (Sulfide)'; electricity row 125 cols 5, 9"}
    return out


def rerun(m: dict, x_us: dict, x_in: dict) -> dict[str, float]:
    """kg per kg of product after re-basing E_m to Indian electricity; also GREET (US) GHG for reference."""
    e = m["elec_in_mmbtu"]
    adj = {k: (m["greet"][k] - e * x_us[k] + e * x_in[k]) / 1000 / SHORT_TON_KG for k in ("co2", "ch4", "n2o")}
    adj["ghg"] = adj["co2"] + GWP_CH4 * adj["ch4"] + GWP_N2O * adj["n2o"]
    adj["ghg_greet_us"] = m["greet"]["ghg"] / 1000 / SHORT_TON_KG
    adj["elec_kwh_per_kg"] = e * KWH_PER_MMBTU / SHORT_TON_KG
    return adj


def build_template() -> tuple[dict, dict]:
    x_us, x_in = us_electricity(), india_electricity()
    ped = {"reliability": 3, "completeness": 2, "temporal": 2, "geographic": 4, "technological": 3}
    procs, results = [], {}
    for key, m in materials().items():
        r = rerun(m, x_us, x_in)
        results[key] = r
        span = (f"GREET (US) {r['ghg_greet_us']:.3f} kg CO2e/kg; {r['elec_kwh_per_kg']:.2f} kWh/kg re-based "
                f"from US mix to India {x_in['ef_kg_kwh']:.3f} kg CO2/kWh (CEA v22 FY {EF_IN_FY})")
        prov = {"source_id": SOURCE_ID, "table_ref": m["locator"], "quoted_span": span}
        procs.append({
            "id": f"{key}-greet-in-2023", "name": f"{m['name']}, GREET 2025 re-run with Indian electricity",
            "reference_flow_id": key, "reference_amount": 1, "reference_unit": "kg",
            "state_code": "IN", "year": 2023, "tech_route": "GREET proxy, Indian electricity", "gapfill_level": 4,
            "exchanges": [
                {"flow_id": "co2-fossil-air", "direction": "output", "amount": round(r["co2"], 6), "unit": "kg",
                 "pedigree": ped, "provenance": prov},
                {"flow_id": "ch4-fossil-air", "direction": "output", "amount": round(r["ch4"], 8), "unit": "kg",
                 "pedigree": ped, "provenance": prov},
                {"flow_id": "n2o-air", "direction": "output", "amount": round(r["n2o"], 9), "unit": "kg",
                 "pedigree": ped, "provenance": prov},
            ]})
    flows = [{"id": k, "name": m["name"], "kind": "technosphere", "unit": "kg"} for k, m in materials().items()]
    flows += [{"id": "co2-fossil-air", "name": "Carbon dioxide, fossil", "kind": "elementary", "unit": "kg", "category": "air/unspecified"},
              {"id": "ch4-fossil-air", "name": "Methane, fossil", "kind": "elementary", "unit": "kg", "category": "air/unspecified"},
              {"id": "n2o-air", "name": "Dinitrogen monoxide", "kind": "elementary", "unit": "kg", "category": "air/unspecified"}]
    template = {"template_version": "1.0", "submitter": "etl:ingestion.etl.greet",
                "sources": [{"id": SOURCE_ID, "title": "R&D GREET 2025 Rev1 (GREET1 and GREET2 Excel models)",
                             "publisher": "Argonne National Laboratory", "year": 2025, "tier": 3,
                             "licence": "GREET-public", "url": "https://greet.anl.gov", "sha256": ZIP_SHA256,
                             "notes": "Tier-3 international proxy, re-run with Indian electricity (gap-filling level 4)"}],
                "flows": flows, "processes": procs}
    return template, results


def main() -> int:
    from ingestion.etl.cea_baseline import sha256
    from integration.validate import check_process_payload

    print(f"{ZIP.name}: sha256 {'OK' if sha256(ZIP) == ZIP_SHA256 else 'CHANGED'}")
    x_us, x_in = us_electricity(), india_electricity()
    print(f"US-mix electricity in GREET: {x_us['ghg'] / KWH_PER_MMBTU / 1000:.3f} kg CO2e/kWh; "
          f"India FY {EF_IN_FY}: {x_in['ef_kg_kwh']:.3f} kg CO2/kWh")
    t, res = build_template()
    print(f"{'material':18s} {'kWh/kg':>7s} {'GREET US':>9s} {'India':>7s}  kg CO2e/kg")
    for k, r in res.items():
        print(f"{k:18s} {r['elec_kwh_per_kg']:7.2f} {r['ghg_greet_us']:9.3f} {r['ghg']:7.3f}  ({r['ghg'] / r['ghg_greet_us'] - 1:+.0%})")
    bad = [c for c in check_process_payload(t) if not c["passed"]]
    if bad:
        print(bad)
        return 1
    OUT.write_text(json.dumps(t, indent=2) + "\n")
    print(f"-> {OUT.relative_to(ROOT)}: {len(t['processes'])} processes, all integration checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
