"""Grain ethanol RE-RUN WITH INDIAN ENERGY (gap-filling level 4), GREET 2025 Rev1 + CEA.

Round 1 PDF §5: "international proxy re-run with Indian energy"; Table 3 (N2): "E20 by feedstock (maize,
FCI rice, cane juice, molasses) + LUC toggle". Grain (maize, FCI rice, damaged grain) is 69 % of Indian
ethanol (PPAC, ESY 2024-25) and the only route with fossil process energy; cane juice and molasses
distilleries are bagasse-fired (RED II processing 1.3 g/MJ), so re-basing their energy changes nothing.

GREET1 'EtOH', dry-mill corn ethanol WITHOUT corn-oil extraction (well-to-pump, g / mmBtu ethanol):

    WTP_IN = F + P + Q (x_heat,IN - x_NG,US) + (E_conv + E_farm) (x_el,IN - x_el,US)

  F, P      feedstock and fuel stages (GREET summary 'GHGs'; DGS displacement credit as in GREET)
  Q         process natural gas, Btu/gal / LHV ethanol (76 330 Btu/gal, Fuel_Specs)
  E_conv    plant electricity; E_farm  corn-farming electricity (per bushel / yield)
  x_NG,US   GREET 'NG as stationary fuel' upstream + EF sheet NG industrial boiler (50/50 large/small)
  x_heat,IN coal: CEA CO2 Database v22 User Guide App. B Indian coal 95.8 g CO2/MJ (NCV) x oxidation 0.98,
            + GREET coal-boiler CH4/N2O + GREET 'Coal to power plants' upstream (proxy)
            biomass (low end): GREET agri-residue large industrial boiler CH4/N2O, biogenic CO2 = 0
  x_el      GREET US mix (ingestion.etl.greet.us_electricity) -> CEA national FY 2023-24 (A-M-10)

  central = coal boiler;  low = residue-biomass boiler;
  high = central + (r - 1) P_IN, r = RED II Annex V Part D default/typical processing ratio (1.40)

Other cereals (FCI rice, damaged grain) = maize x RED II (other cereals / maize) for the same process-fuel
case (lignite CHP 59.5 / 56.3), which carries RED's crop-specific cultivation difference (A-N2-11).

Assumptions register:
  A-N2-10  Indian grain distilleries: dry mill, DDGS co-product, no corn-oil extraction; GREET process-heat
           demand (fuel Btu) kept when NG is replaced by coal (boiler efficiency difference not modelled).
  A-N2-11  Rice / damaged grain scaled from maize by RED II's cereal ratio (no rice pathway in GREET).
  A-N2-12  Indian coal upstream = GREET US coal to power plants (mostly mine methane; Indian opencast
           mining is lower -> conservative). Residue biomass carries no upstream burden.
  A-N2-13  Only energy is re-based; chemicals, enzymes and fertiliser keep GREET (US) factors; ILUC stays
           on the separate LUC toggle (RED II Annex VIII), GREET's own LUC is not used.

Run:  python -m ingestion.etl.greet_ethanol      (rewrites the grain 'wtt' rows of fuels/pathways.csv)
"""
from __future__ import annotations

import re
from functools import cache

import pandas as pd

from ingestion.etl import greet
from ingestion.etl.greet import G1, KWH_PER_MMBTU, GreetFormatError, _cell, _sheet
from ingestion.snapshot import snapshot

MJ_PER_MMBTU = 1055.05585
GWP_CH4, GWP_N2O = greet.GWP_CH4, greet.GWP_N2O
C_VOC, C_CO = 0.85 * 44 / 12, 44 / 28            # GREET: carbon in VOC and CO counted as CO2
CEA_GUIDE = greet.ROOT / "data" / "raw" / "cea" / "2._User_Guide_–_Version_22.0.pdf"
CEA_SOURCE = "cea-co2-baseline-v22"
PATHWAYS = greet.ROOT / "fuels" / "pathways.csv"
RED_LIGNITE_CHP = {"maize": 56.3, "other_cereals": 59.5}           # Annex V Part A typical, g/MJ
RED_PROC = {"maize": (28.6, 40.1), "other_cereals": (30.3, 42.5)}  # Annex V Part D processing typical/default


def _combustion(ef: list[list], col: int, co2: float | None = None) -> float:
    """GHG g/mmBtu fuel from GREET EF sheet column (rows: VOC 6, CO 7, CH4 14, N2O 15, CO2 16)."""
    voc, co = _cell(ef, 6, col, "VOC"), _cell(ef, 7, col, "CO")
    ch4, n2o = _cell(ef, 14, col, "CH4"), _cell(ef, 15, col, "N2O")
    co2 = _cell(ef, 16, col, "CO2") + C_VOC * voc + C_CO * co if co2 is None else co2
    return co2 + GWP_CH4 * ch4 + GWP_N2O * n2o


@cache
def indian_coal_co2() -> float:
    """g CO2 per mmBtu (NCV) of Indian coal, from CEA User Guide v22 Appendix B."""
    import pdfplumber

    with pdfplumber.open(CEA_GUIDE) as pdf:
        text = next(t for p in pdf.pages if "Appendix B" in (t := p.extract_text() or "") and "Oxidation Factor" in t)
    ncv = re.search(r"EF based on NCV gCO2 /MJ ([\d.]+)", text)
    ox = re.search(r"Oxidation Factor - ([\d.]+)", text)
    if not (ncv and ox):
        raise GreetFormatError("CEA User Guide Appendix B layout changed")
    return float(ncv.group(1)) * float(ox.group(1)) * MJ_PER_MMBTU


@snapshot
@cache
def fuel_factors() -> dict[str, float]:
    ef, ng, coal = _sheet(G1, "EF"), _sheet(G1, "NG"), _sheet(G1, "Coal")
    if "Natural Gas as Stationary" not in str(ng[110][1]) or "Coal to Power Plants" not in str(coal[69][1]):
        raise GreetFormatError("NG / Coal summary layout moved")
    if "Coal" not in str(ef[3][27]) or "Industrial Boiler" not in str(ef[4][29]) or "Large Industrial" not in str(ef[4][47]):
        raise GreetFormatError("EF stationary combustion layout moved")
    ng_up, coal_up = _cell(ng, 133, 1, "GHGs"), _cell(coal, 90, 1, "GHGs")
    ng_comb = 0.5 * (_combustion(ef, 1) + _combustion(ef, 2))           # large / small industrial boiler
    coal_comb_in = _combustion(ef, 29, co2=indian_coal_co2())
    bio = GWP_CH4 * _cell(ef, 14, 47, "CH4") + GWP_N2O * _cell(ef, 15, 47, "N2O")   # agri-residue boiler
    return {"ng_us": ng_up + ng_comb, "coal_in": coal_up + coal_comb_in, "biomass": bio,
            "ng_upstream": ng_up, "coal_upstream": coal_up, "coal_co2_in": indian_coal_co2()}


@cache
def dry_mill() -> dict[str, float]:
    """GREET dry-mill corn ethanol w/o corn-oil extraction: stages (g/mmBtu) and energy (mmBtu or kWh / mmBtu)."""
    e, fs = _sheet(G1, "EtOH"), _sheet(G1, "Fuel_Specs")
    if "Dry Milling Corn Ethanol w/o Corn Oil" not in str(e[656][2]) or "Dry Mill Ethanol Production w/o Corn Oil" not in str(e[553][13]):
        raise GreetFormatError("EtOH: dry-mill columns moved")
    lhv = _cell(fs, 32, 1, "Ethanol")
    stage = {}
    for k, col in (("feed", 2), ("fuel", 3)):
        co2v, ch4, n2o, ghg = (_cell(e, r, col, lab, 1) for r, lab in
                               ((677, "CO2 (w/ C in VOC & CO)"), (674, "CH4"), (675, "N2O"), (678, "GHGs")))
        if abs((co2v + GWP_CH4 * ch4 + GWP_N2O * n2o) / ghg - 1) > 0.002:
            raise GreetFormatError("EtOH: GHG != CO2v + AR6 CH4/N2O")
        stage[k] = ghg
    if _cell(e, 576, 13, "Coal", 1) != 0:
        raise GreetFormatError("EtOH: dry mill already uses coal")
    yield_gal_bu = _cell(e, 150, 2, "Ethanol or corn oil yield", 1)
    return {"feed": stage["feed"], "fuel": stage["fuel"], "lhv_btu_gal": lhv,
            "q_ng": _cell(e, 575, 13, "Natural gas", 1) / lhv,
            "e_conv_kwh": _cell(e, 579, 13, "Electricity", 1) / lhv * KWH_PER_MMBTU,
            "e_farm_kwh": _cell(e, 579, 2, "Electricity", 1) / (yield_gal_bu * lhv) * KWH_PER_MMBTU}


def rerun() -> dict[str, float]:
    """g CO2e / MJ ethanol, well-to-pump, excl. ILUC."""
    d, f = dry_mill(), fuel_factors()
    x_us = greet.us_electricity()["ghg"] / KWH_PER_MMBTU            # g / kWh
    x_in = greet.india_electricity()["co2"] / KWH_PER_MMBTU
    d_el = (d["e_conv_kwh"] + d["e_farm_kwh"]) * (x_in - x_us)
    out = {"greet_us": (d["feed"] + d["fuel"]) / MJ_PER_MMBTU, "x_el_us": x_us, "x_el_in": x_in}
    for case, heat in (("coal", f["coal_in"]), ("biomass", f["biomass"])):
        fuel_in = d["fuel"] + d["q_ng"] * (heat - f["ng_us"]) + d["e_conv_kwh"] * (x_in - x_us)
        out[f"processing_{case}"] = fuel_in / MJ_PER_MMBTU
        out[f"maize_{case}"] = (d["feed"] + d["fuel"] + d["q_ng"] * (heat - f["ng_us"]) + d_el) / MJ_PER_MMBTU
    r = RED_PROC["maize"][1] / RED_PROC["maize"][0]
    out["maize_high"] = out["maize_coal"] + (r - 1) * out["processing_coal"]
    s = RED_LIGNITE_CHP["other_cereals"] / RED_LIGNITE_CHP["maize"]
    for k in ("coal", "biomass", "high"):
        out[f"cereals_{k}"] = out[f"maize_{k}"] * s
    return out


def pathway_rows(res: dict[str, float]) -> pd.DataFrame:
    ped = {"rel": 2, "comp": 2, "temp": 2, "geo": 3, "tech": 3}
    loc = ("EtOH dry mill w/o oil extraction, NG->Indian coal boiler (CEA v22 App. B), US->India grid (CEA v22 "
           "FY2023-24); low = residue boiler; high = RED II default/typical processing ratio")
    rows = [("maize", "maize", loc, "A-N2-10/12/13 re-run with Indian energy")]
    for f in ("fci_rice", "damaged_grain"):
        rows.append((f, "cereals", loc + "; x RED II other cereals/maize", "A-N2-11 scaled from maize by RED II cereal ratio"))
    return pd.DataFrame([{"pathway": p, "component": "wtt", "value_g_per_mj": round(res[f"{k}_coal"], 1),
                          "low": round(res[f"{k}_biomass"], 1), "high": round(res[f"{k}_high"], 1),
                          "source_id": greet.SOURCE_ID, "locator": loc_, **ped, "note": note}
                         for p, k, loc_, note in rows])


def update_pathways(res: dict[str, float]) -> pd.DataFrame:
    df = pd.read_csv(PATHWAYS)
    new = pathway_rows(res).set_index(["pathway", "component"])
    df = df.set_index(["pathway", "component"])
    missing = set(new.index) - set(df.index)
    if missing:
        raise KeyError(f"pathways.csv lacks {missing}")
    df.loc[new.index, new.columns] = new
    df = df.reset_index()
    df.to_csv(PATHWAYS, index=False, float_format="%g")
    return df


def main() -> int:
    d, f, r = dry_mill(), fuel_factors(), rerun()
    print(f"GREET dry mill (w/o oil): NG {d['q_ng'] * 1000:.0f} kBtu/mmBtu EtOH, electricity "
          f"{d['e_conv_kwh']:.2f} + farming {d['e_farm_kwh']:.2f} kWh/mmBtu")
    print(f"heat factors g CO2e/mmBtu fuel: NG (US, incl. upstream {f['ng_upstream']:.0f}) {f['ng_us']:.0f}; "
          f"Indian coal {f['coal_in']:.0f} (CEA CO2 {f['coal_co2_in']:.0f} + upstream {f['coal_upstream']:.0f}); "
          f"residue biomass {f['biomass']:.0f}")
    print(f"electricity g/kWh: US {r['x_el_us']:.0f} -> India {r['x_el_in']:.0f}")
    print(f"maize ethanol WTP excl. ILUC, g CO2e/MJ: GREET (US) {r['greet_us']:.1f} -> India coal {r['maize_coal']:.1f} "
          f"(biomass {r['maize_biomass']:.1f}, high {r['maize_high']:.1f}); RED II lignite CHP 56.3")
    print(f"  processing stage India coal {r['processing_coal']:.1f} vs RED II lignite CHP 28.6 typical")
    print(f"FCI rice / damaged grain: {r['cereals_coal']:.1f} (low {r['cereals_biomass']:.1f}, high {r['cereals_high']:.1f}); "
          f"RED II other cereals lignite CHP 59.5")
    update_pathways(r)
    print(f"-> {PATHWAYS.relative_to(greet.ROOT)}: maize / fci_rice / damaged_grain wtt rows re-run")
    write_fuel_factors(f)
    print(f"-> {FACTORS.relative_to(greet.ROOT)}: heat factors (read by engine/scenario.grid_lc, A-U-03)")
    return 0


FACTORS = greet.ROOT / "data" / "processed" / "greet_fuel_factors.parquet"


def write_fuel_factors(f: dict[str, float] | None = None) -> None:
    """Persist fuel_factors() so the API does not parse the CEA guide PDF per process (~15 s)."""
    import pandas as pd
    FACTORS.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([f or fuel_factors()]).to_parquet(FACTORS, index=False)


if __name__ == "__main__":
    raise SystemExit(main())
