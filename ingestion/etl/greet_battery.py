"""Electricity in the Li-ion chain, from GREET 2025 Rev1 (GREET2), for CS-B cell-origin scenarios (Round 1 PDF §4.6:
"imported cells vs. domestic assembly with imported materials vs. a 2030 fully domestic chain").

Moving a step to India changes only the electricity it buys: Delta = E x (EF_India - EF_GREET location). This
module returns E per step and the grid GREET assumed for it; engine/battery.py applies the change.

  step          GREET sheet / location                                            unit        GREET grid
  cells         Battery_Assembly 'Lithium Ion LDV BEV per kWh' (manufacturing.py)  kWh/kWh     China (A-M-20)
  cathode-nmc811 Other_Cathodes row 87 'Electricity', 'Production of LiNi0.8...'   kWh/kg CAM  US (row 46)
  cathode-lfp   Other_Cathodes row 87, 'LFP ... hydrothermal'  (heat only: 0)      kWh/kg CAM  US
  graphite      Anode row 109 'Electricity', synthetic graphite (Wang et al.)      kWh/kg      China (row 212)
                stages pre-treatment, coating & granulation, graphitization,
                carbonization, post-treatment, + 0.27 t/t crucible (Wang)

Assumptions register:
  A-B-01  "Domestic" moves only the final conversion steps to India: cell manufacturing; cathode active material
          synthesis (the lithiation step, not the precursor hydroxide or the lithium / nickel / cobalt / iron
          chemicals, which stay imported: India has no lithium refining); synthetic graphite production (coke
          imported). Heat and process emissions keep GREET values.
  A-B-02  Graphite electricity is the sum of the Wang et al. stage electricity per ton of each stage's output
          (GREET 'Synthetic graphite' = Wang et al., share 1.0) plus crucible consumption x crucible electricity;
          stage yields close to 1 are not chained (upper side, <= 15 %).
  A-B-03  GREET's cathode electricity is the US mix (Other_Cathodes row 46: US 1.0), anode and cells China.

Recycling (CS-B 'recycling vs. second life'), GREET2 'Battery Recycling' (EverBatt inputs), hydrometallurgical route:
  burden    rows 107-126 summary, pre-processing 'For hydrometallurgical recycling' + 'Hydrometallurgical processing',
            g GHG per short ton of battery cells, per chemistry
  yields    rows 42-47 'Process outputs', hydrometallurgical columns: t recovered per t cells (CoSO4, NiSO4, Li2CO3,
            MnSO4, graphite)
  virgin    Other_Cathodes section 5 (rows 150-179) for NiSO4, CoSO4, MnSO4, Li2CO3 (g per short ton); GHG rebuilt as
            CO2v + 29.8 CH4 + 273 N2O, CO2v = CO2 + VOC 0.85 x 44/12 + CO 0.43 x 44/12 (GREET's carbon ratios; the
            same rebuild is checked against the Battery Recycling summary, which reports both)
  A-B-08  Hydrometallurgical recycling (EverBatt's route for chemistries with low-value cathodes and the route of the
          Indian EPR-registered recyclers); pyrometallurgy and direct recycling are not modelled.
  A-B-09  Cell mass per kWh is derived from graphite: GREET recovers the graphite in the cells, so
          cell kg = pack graphite kg / graphite yield per kg cells (cell-to-pack mass ratio ~0.6, tested).
"""
from __future__ import annotations

from functools import cache

from ingestion.etl import greet
from ingestion.etl.greet import G2, GreetFormatError, _cell, _sheet
from ingestion.etl.manufacturing import cells as greet_cells
from ingestion.snapshot import snapshot

SHORT_TON_KG = 907.18474
KWH_PER_MMBTU = greet.KWH_PER_MMBTU
CAM_COL = {"NMC811": (34, "Production of LiNi0.8Co0.1Mn0.1O2"), "LFP": (43, "Lithium Iron Phosphate Production via hydrothermal")}
WANG_STAGES = {25: "Pre-treatment", 28: "Coating & Granulation", 31: "Graphitization", 34: "Carbonization",
               37: "Post-treatment"}


def _grid(rows: list[list], header_row: int, share_row: int) -> str:
    """0-based rows (as printed); _cell() elsewhere is 1-based."""
    names = {c: str(x).strip() for c, x in enumerate(rows[header_row]) if x not in (None, "")}
    shares = {names[c]: float(rows[share_row][c]) for c in names if isinstance(rows[share_row][c], (int, float))}
    loc = [k for k, v in shares.items() if v == 1.0]
    if len(loc) != 1:
        raise GreetFormatError(f"electricity location not unique: {shares}")
    return loc[0]


@snapshot
@cache
def electricity() -> dict[str, dict]:
    oc = _sheet(G2, "Other_Cathodes")
    if "Electricity" not in str(oc[87][0]) or "Energy use" not in str(oc[80][0]):
        raise GreetFormatError("Other_Cathodes: electricity row moved")
    cam_grid = _grid(oc, 45, 46)
    out = {}
    for chem, (col, lab) in CAM_COL.items():
        if lab not in str(oc[68][col]):
            raise GreetFormatError(f"Other_Cathodes col {col}: expected {lab!r}, found {oc[68][col]!r}")
        e = _cell(oc, 88, col)
        out[f"cathode-{chem.lower()}"] = {"kwh_per_unit": e * KWH_PER_MMBTU / SHORT_TON_KG, "unit": "kg", "grid": cam_grid,
                                          "locator": f"GREET2 Other_Cathodes row 88 'Electricity' (mmBtu/ton), '{lab}'"}
    an = _sheet(G2, "Anode")
    if "Shares of Synthetic" not in str(an[5][0]) or _cell(an, 8, 1) != 1.0:
        raise GreetFormatError("Anode: synthetic graphite source share (Wang = 1.0) moved or changed")
    if "Synthetic graphite (Wang" not in str(an[89][25]) or "Electricity" not in str(an[109][0]):
        raise GreetFormatError("Anode: Wang stage table moved")
    for c, lab in WANG_STAGES.items():
        if str(an[90][c]).strip() != lab:
            raise GreetFormatError(f"Anode row 91 col {c}: expected {lab!r}")
    if "Graphite crucible (Wang" not in str(an[89][58]) or "Graphite crucible (Wang" not in str(an[64][0]):
        raise GreetFormatError("Anode: crucible columns moved")
    e = sum(_cell(an, 110, c) for c in WANG_STAGES) + _cell(an, 65, 11) * _cell(an, 110, 58)
    out["graphite"] = {"kwh_per_unit": e * KWH_PER_MMBTU / SHORT_TON_KG, "unit": "kg", "grid": _grid(an, 211, 212),
                       "locator": "GREET2 Anode row 110 'Electricity', Synthetic graphite (Wang et al.) stages + "
                                  "crucible 0.27 t/t (row 65)"}
    c = greet_cells()["li-ion-cells-bev"]
    out["cells"] = {"kwh_per_unit": c["elec_in_mmbtu"] * KWH_PER_MMBTU, "unit": "kWh", "grid": "China",
                    "locator": f"GREET2 Battery_Assembly '{c['label']}' electricity (manufacturing.py)"}
    return out


RECYCLED = {   # Battery Recycling row (1-based) -> recovered product id
    42: "CoSO4", 44: "graphite", 45: "Li2CO3", 46: "MnSO4", 47: "NiSO4"}
RECYCLE_CHEMS = {"NMC811": 3, "LFP": 6}      # offset within each 7-column chemistry block (NMC111 = 0)
VIRGIN_COL = {"NiSO4": 4, "CoSO4": 5, "MnSO4": 6, "Li2CO3": 21}   # Other_Cathodes section 5 (0-based columns)
C_VOC, C_CO, C_CO2 = 0.85, 0.43, 12 / 44


def _ghg(rows: list[list], col: int, voc: int, co: int, co2: int, ch4: int, n2o: int) -> float:
    """g GHG/ton from 1-based rows of a GREET emission block."""
    v = lambda r: _cell(rows, r, col)
    co2v = v(co2) + v(voc) * C_VOC / C_CO2 + v(co) * C_CO / C_CO2
    return co2v + greet.GWP_CH4 * v(ch4) + greet.GWP_N2O * v(n2o)


@snapshot
@cache
def recycling() -> dict[str, dict]:
    """{chem: {'burden_kg_per_kg_cells', 'yield': {product: kg/kg cells}}} plus 'virgin': {product: kg CO2e/kg}."""
    br = _sheet(G2, "Battery Recycling")
    if "Hydrometallurgical processing" not in str(br[38][11]) or "For hydrometallurgical" not in str(br[103][11]) \
            or "Hydrometallurgical processing" not in str(br[103][32]) or "GHGs" not in str(br[125][0]):
        raise GreetFormatError("Battery Recycling: hydrometallurgical columns moved")
    # GHG rebuild check on the sheet's own summary (it reports CO2v as well)
    for c in (11, 32):
        got = _ghg(br, c, 114, 115, 124, 122, 123)
        if abs(got / _cell(br, 126, c) - 1) > 1e-3:
            raise GreetFormatError(f"Battery Recycling col {c}: GHG rebuild {got:.0f} != {_cell(br, 126, c):.0f}")
    out: dict[str, dict] = {}
    for chem, k in RECYCLE_CHEMS.items():
        if str(br[104][11 + k]).replace("(", "").replace(")", "") != chem or str(br[39][11 + k]).replace("(", "").replace(")", "") != chem:
            raise GreetFormatError(f"Battery Recycling: {chem} column moved")
        burden = _cell(br, 126, 11 + k) + _cell(br, 126, 32 + k)
        yields = {}
        for r, prod in RECYCLED.items():
            lab = str(br[r - 1][0])
            if prod not in lab.replace("Graphite", "graphite"):
                raise GreetFormatError(f"Battery Recycling row {r}: expected {prod}, found {lab!r}")
            yields[prod] = _cell(br, r, 11 + k)
        out[chem] = {"burden_kg_per_kg_cells": burden / SHORT_TON_KG / 1000, "yield": yields,
                     "locator": f"GREET2 Battery Recycling rows 107-126 / 42-47, hydrometallurgical, {chem}"}
    oc = _sheet(G2, "Other_Cathodes")
    if "Material Production for Other Cathodes" not in str(oc[149][0]):
        raise GreetFormatError("Other_Cathodes section 5 moved")
    virgin = {}
    for prod, c in VIRGIN_COL.items():
        if f"({prod})" not in str(oc[150][c]):
            raise GreetFormatError(f"Other_Cathodes row 151 col {c}: expected {prod}")
        virgin[prod] = _ghg(oc, c, 160, 161, 170, 168, 169) / SHORT_TON_KG / 1000
    out["virgin"] = virgin
    return out


@snapshot
@cache
def greet_grid_kg_per_kwh() -> dict[str, float]:
    """Life-cycle GHG of GREET's US and China electricity, kg CO2e/kWh."""
    from ingestion.etl.manufacturing import china_electricity
    us, cn = greet.us_electricity(), china_electricity()
    return {"US": us["ghg"] / 1000 / KWH_PER_MMBTU, "China": cn["ghg"] / 1000 / KWH_PER_MMBTU}


def main() -> int:
    for k, v in electricity().items():
        print(f"{k:16s} {v['kwh_per_unit']:7.2f} kWh/{v['unit']}  GREET grid {v['grid']}")
    print({k: round(v, 3) for k, v in greet_grid_kg_per_kwh().items()}, "kg CO2e/kWh")
    r = recycling()
    for chem in RECYCLE_CHEMS:
        print(f"recycling {chem}: {r[chem]['burden_kg_per_kg_cells']:.2f} kg CO2e/kg cells; yields",
              {k: round(v, 3) for k, v in r[chem]['yield'].items()})
    print("virgin kg CO2e/kg", {k: round(v, 2) for k, v in r["virgin"].items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
