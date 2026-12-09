"""ETL: factors for the four EF 3.1 indicators beyond GWP100 (Round 1 PDF §4.1 "PM, acidification, mineral resources
and water per EF 3.1"; Table 4 'Representative'). Writes data/processed/indicator_factors.json, read by
engine/indicators.py. No signed-off value changes: the factors live beside the GHG inventory, not in it.

  characterisation   EF 3.1 (data/raw/ef31/EF-LCIAMethod_CF(EF-v3.1).ods), read by flow UUID:
                       particulate matter  disease incidence / kg   PM2.5, NOx, SO2, NH3 (precursors)
                       acidification       mol H+ eq / kg           NOx, SO2, NH3
                       water use           m3 world eq / m3         AWARE country factors (India, China, US)
                       minerals and metals kg Sb eq / kg            ADP ultimate reserve, by element
  emission ratios    kg pollutant (and m3 water) per kg fossil CO2 of a process, by class:
                       Indian disclosures, FY 2025-26 BRSR, checked against the cited page:
                         electricity      NTPC            (stack NOx, SOx, PM; water consumed; Scope 1)
                         steel            Tata Steel      (standalone)
                         aluminium        Hindalco        (aluminium and copper)
                         car assembly     Maruti Suzuki   (site emissions + Scope 2 at the NTPC ratio)
                       everything else: EXIOBASE 3 cradle-to-gate intensities of the matching product and region
                       (ingestion/etl/exiobase.py), India for re-run materials, China for cells, cell materials,
                       magnets and electronics, US for GREET-as-published minor materials
  vehicle operation  GREET1 'Vehicles' (grams per mile, baseline gasoline and dedicated CNG car): exhaust PM2.5,
                     brake and tyre wear PM2.5, SOx; NOx at the BS VI type-approval limit for M1 spark-ignition
                     cars, 0.06 g/km (ICCT 2016 Fig. 2; BS VI fuel 10 ppm sulphur, p.8)
  element content    kg element per kg of BOM material (stoichiometry; GREET lead-acid battery 69 % lead)

Assumptions register:
  A-IND-01  Representative scope (PDF Table 4): a process's NOx, SO2, PM2.5, NH3 and water are its fossil CO2 times
           the pollutant-to-CO2 ratio of its class. Indian processes with a BRSR (power, steel, aluminium, assembly)
           use that company's FY 2025-26 ratio; the rest use EXIOBASE 3 cradle-to-gate ratios of the matching product
           and region. Combustion dominates both CO2 and these pollutants, so the ratio carries the fuel mix; it
           misses process emissions without CO2 (e.g. agricultural NH3, except where EXIOBASE carries it).
  A-IND-02  Car assembly: Maruti Suzuki FY 2025-26 site NOx, SOx and PM plus its Scope 2 electricity at the NTPC
           ratio, per tonne of Scope 1 + 2 CO2; used for every assembly process.
  A-IND-03  Hindalco's ratios include its copper smelter (SO2 to sulphuric acid): they are a high estimate for
           aluminium alone. Its captive power appears in Scope 1, so aluminium processes that also buy captive
           electricity count that power's pollutants once in the electricity process and partly again here.
  A-IND-04  Use phase: BEV electricity = generation CO2 (use-stage CO2 without the upstream uplift) x NTPC ratios;
           liquid and gas fuels = well-to-tank CO2e x EXIOBASE ratio of India's motor gasoline, biogasoline
           (ethanol share, without land-use change) or natural gas; tailpipe NOx = BS VI limit 0.06 g/km (an upper
           bound for type approval; GREET's US value, 0.024 g/km, is the low end); exhaust PM2.5 and SOx from GREET
           (US Tier 3 fuel is also 10 ppm S); CNG SOx 0. Brake and tyre wear PM2.5 (GREET) for every powertrain.
  A-IND-05  Coarse PM (PM10-2.5) is not counted: EXIOBASE's PM10 rows are smaller than its PM2.5 rows, so they are
           not total PM10; PM2.5 and its precursors carry the EF 3.1 indicator. BRSR 'particulate matter' is total
           stack PM and is counted as PM2.5: an upper bound for power, steel, aluminium and assembly.
  A-IND-06  Water = blue water consumed (EXIOBASE 'Water Consumption Blue', BRSR 'total volume of water
           consumption'), weighted with the AWARE factor of the country of use: India 29.4, China 42.4, US (from
           the EF package) m3 world eq per m3.
  A-IND-07  Minerals and metals = element content of the BOM (production and maintenance replacements) x EF 3.1
           ADP factors. Stoichiometric cathodes (LiFePO4, LiNi0.6Mn0.2Co0.2O2, LiNi0.8Mn0.1Co0.1O2), Nd2Fe14B
           magnets, AISI 304 stainless (18 % Cr, 8 % Ni), GREET lead-acid battery (69 % lead), PGM = platinum
           (as A-M-17). EF 3.1 has no factor for neodymium, dysprosium or natural graphite, and GREET gives no
           element breakdown of electronics: those are not characterised (a known gap of the method and data).
  A-IND-08  Deterministic: the four indicators are reported at the modes, without Monte Carlo. Maintenance = the
           replaced parts through the process matrix (refrigerant leakage has no inventory here); end of life = its
           CO2e x the NTPC ratio (dismantling and shredding run on electricity). The N6 cell-origin and recycled-
           content switches and the N5 closure change GWP100 only.

Run:  python -m ingestion.etl.indicators   -> data/processed/indicator_factors.json
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ODS = ROOT / "data" / "raw" / "ef31" / "EF-LCIAMethod_CF(EF-v3.1).ods"
EXIO = ROOT / "data" / "processed" / "exiobase2024_pollutant_intensities.csv"
G1 = ROOT / "data" / "raw" / "greet" / "extracted" / "GREET1_2025_Rev1.xlsm"
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed" / "indicator_factors.json"
MILE_KM = 1.609344
AIR = "Emissions to air, unspecified"
POLLUTANTS = ("nox", "sox", "pm25", "nh3")

METHODS = {"pm": ("EF-particulate Matter", "disease incidence"), "acidification": ("Acidification", "mol H+ eq"),
           "water": ("Water use", "m3 world eq"), "resources": ("Resource use, minerals and metals", "kg Sb eq")}
EF_FLOWS = {"pm25": "particles (PM2.5)", "nox": "nitrogen oxides", "sox": "sulfur dioxide", "nh3": "ammonia"}
ELEMENTS = ("aluminium", "boron", "chromium", "cobalt", "copper", "gold", "iron", "lead", "lithium", "magnesium",
            "manganese", "nickel", "palladium", "phosphorus", "platinum", "silver", "tin", "zinc")
WATER_REGIONS = ("IN", "CN", "US")


def _m(*xs):            # molar masses (IUPAC 2021 standard atomic weights, rounded)
    return sum(xs)


LI, FE, P, O, NI, MN, CO, ND, B = 6.94, 55.845, 30.974, 15.999, 58.693, 54.938, 58.933, 144.24, 10.81
_LFP = _m(LI, FE, P, 4 * O)
_NMC622 = _m(LI, 0.6 * NI, 0.2 * MN, 0.2 * CO, 2 * O)
_NMC811 = _m(LI, 0.8 * NI, 0.1 * MN, 0.1 * CO, 2 * O)
_NDFEB = _m(2 * ND, 14 * FE, B)
COMPOSITION = {            # kg element per kg of BOM material (A-IND-07)
    "steel": {"iron": 1.0}, "cast-iron": {"iron": 1.0},
    "steel-stainless": {"chromium": 0.18, "nickel": 0.08, "iron": 0.74},
    "aluminium-cast": {"aluminium": 1.0}, "aluminium-wrought": {"aluminium": 1.0},
    "copper": {"copper": 1.0}, "copper-wire": {"copper": 1.0},
    "magnesium": {"magnesium": 1.0}, "nickel": {"nickel": 1.0}, "zinc": {"zinc": 1.0},
    "pgm": {"platinum": 1.0}, "gold": {"gold": 1.0},
    "battery-lead-acid": {"lead": 0.69},
    "cathode-lfp": {"lithium": LI / _LFP, "iron": FE / _LFP, "phosphorus": P / _LFP},
    "cathode-nmc622": {"lithium": LI / _NMC622, "nickel": 0.6 * NI / _NMC622, "manganese": 0.2 * MN / _NMC622,
                       "cobalt": 0.2 * CO / _NMC622},
    "cathode-nmc811": {"lithium": LI / _NMC811, "nickel": 0.8 * NI / _NMC811, "manganese": 0.1 * MN / _NMC811,
                       "cobalt": 0.1 * CO / _NMC811},
    "ndfeb-magnet": {"iron": 14 * FE / _NDFEB, "boron": B / _NDFEB},      # neodymium: no EF 3.1 factor
}

# BRSR FY 2025-26 rows: (label, value, unit) as printed, checked on the page (digits only)
BRSR = {
    "electricity": {"source_id": "ntpc-brsr-2025-26", "file": "brsr/NTPC_04082026185539_20260804_STEX_INTIMATIONBRSR_Signed.pdf",
                    "page": 21, "company": "NTPC Ltd", "scale_t": 1.0,
                    "rows": {"nox": "5,38,969.99", "sox": "12,47,429.06", "pm25": "65,081.33",
                             "water_kl": "96,75,49,046.55", "scope1": "30,90,07,966.99"}},
    "steel": {"source_id": "tata-steel-brsr-2025-26", "file": "brsr/brsr.pdf", "page": [45, 46, 47],
              "company": "Tata Steel Ltd (standalone)", "scale_t": 1000.0,
              "rows": {"nox": "27", "sox": "67", "pm25": "9", "water_ml": "99,055", "scope1_mt": "64"}},
    "aluminium": {"source_id": "hindalco-brsr-2025-26",
                  "file": "brsr/hindalco-business-responsibility-sustainability-report-2026.pdf", "page": [19, 20],
                  "company": "Hindalco Industries Ltd", "scale_t": 1000.0,
                  "rows": {"nox": "40.01", "sox": "81.99", "pm25": "10.51", "water_kl": "72,503,499.70",
                           "scope1_mt": "24.91"}},
    "assembly": {"source_id": "msil-integrated-report-2025-26", "file": "manufacturing/MSIL_IR_2025-26_HR_updated_1.pdf",
                 "page": [163, 164], "company": "Maruti Suzuki India Ltd", "scale_t": 1.0,
                 "rows": {"nox": "482", "sox": "3", "pm25": "331", "water_kl": "3,519,504", "scope1": "297,556",
                          "scope2": "350,024"}},
}
SPANS = {"nox": "NOx", "sox": "SOx", "pm25": "Particulate matter (PM)", "water_kl": "Total volume of water consumption",
         "water_ml": "Total volume of water consumption", "scope1": "Total Scope 1 emissions",
         "scope1_mt": "Total Scope 1 emissions", "scope2": "Total Scope 2 emissions"}

# process id -> class (BRSR class, or EXIOBASE (region, product))
EXIO_CLASSES = {
    "copper": ("IN", "Copper products"), "glass": ("IN", "Glass and glass products"),
    "rubber": ("IN", "Rubber and plastic products (25)"), "plastics": ("IN", "Plastics, basic"),
    "cells": ("CN", "Electrical machinery and apparatus n.e.c. (31)"), "cell-chemicals": ("CN", "Chemicals nec"),
    "electronics": ("CN", "Radio, television and communication equipment and apparatus (32)"),
    "magnets": ("CN", "Other non-ferrous metal products"), "precious": ("US", "Precious metals"),
    "nonferrous-us": ("US", "Other non-ferrous metal products"), "zinc-us": ("US", "Lead, zinc and tin and products thereof"),
    "steel-us": ("US", "Basic iron and steel and of ferro-alloys and first products thereof"),
    "foundry-us": ("US", "Foundry work services"), "chemicals-us": ("US", "Chemicals nec"),
    "composites-us": ("US", "Plastics, basic"), "battery-us": ("US", "Electrical machinery and apparatus n.e.c. (31)"),
    "road": ("IN", "Other land transportation services"), "rail": ("IN", "Railway transportation services"),
    "sea": ("IN", "Sea and coastal water transportation services"), "petrol": ("IN", "Motor Gasoline"),
    "ethanol": ("IN", "Biogasoline"),
    "natural-gas": ("IN", "Natural gas and services related to natural gas extraction, excluding surveying"),
}
PROCESS_CLASS = [            # first match wins (regex on process id)
    (r"^electricity-", "electricity"), (r"^steel-(crude|automotive)", "steel"),
    (r"^(alumina|aluminium)-", "aluminium"), (r"^vehicle-assembly-", "assembly"),
    (r"^copper", "copper"), (r"^glass", "glass"), (r"^rubber", "rubber"), (r"^(plastic|adhesives)", "plastics"),
    (r"^li-ion-cells", "cells"), (r"^(cathode|graphite|electrolyte)", "cell-chemicals"),
    (r"^electronics", "electronics"), (r"^ndfeb", "magnets"), (r"^(pgm|gold)", "precious"),
    (r"^(magnesium|nickel)", "nonferrous-us"), (r"^zinc", "zinc-us"), (r"^steel-stainless", "steel-us"),
    (r"^cast-iron", "foundry-us"), (r"^(brake|coolant|engine|power|transmission|washer)", "chemicals-us"),
    (r"^(cfrp|gfrp)", "composites-us"), (r"^battery-lead-acid", "battery-us"),
]
TTW = {"petrol": 0.073, "cng": 0.060}   # kg CO2e/MJ combustion, fuels/pathways.csv (ICCT 2021 A.17, A.19)
BS6_NOX_G_KM = 0.06


class IndicatorDataError(RuntimeError):
    pass


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _digits(s: str) -> str:
    return re.sub(r"[^\d]", "", s)


def _near(text: str, label: str, value: str, window: int = 220) -> bool:
    """The value, as printed, within `window` characters after some occurrence of the row label."""
    for m in re.finditer(re.escape(label), text, re.IGNORECASE):
        if re.search(r"(?<![\d,.])" + re.escape(value) + r"(?![\d])", text[m.end(): m.end() + window]):
            return True
    return False


def brsr_ratios() -> dict[str, dict]:
    """kg pollutant and m3 water per kg CO2, per BRSR class; every number found on its page."""
    from ingestion.etl.brsr import _pages
    out = {}
    for cls, d in BRSR.items():
        pages = d["page"] if isinstance(d["page"], list) else [d["page"]]
        path = RAW / d["file"]
        if path.exists():
            text = " ".join(_pages(path)[p - 1] for p in pages)
            missing = [k for k, v in d["rows"].items() if not _near(text, SPANS[k], v)]
            if missing:
                raise IndicatorDataError(f"{cls}: {missing} not after their labels on {d['file']} p.{pages}")
        r = {k: _num(v) for k, v in d["rows"].items()}
        co2 = r["scope1_mt"] * 1e6 if "scope1_mt" in r else r["scope1"]      # t
        t = d["scale_t"]
        water = r["water_ml"] * 1000.0 if "water_ml" in r else r["water_kl"]   # m3 (1 kL = 1 m3, 1 ML = 1000 m3)
        out[cls] = {"nox": r["nox"] * t / co2, "sox": r["sox"] * t / co2, "pm25": r["pm25"] * t / co2, "nh3": 0.0,
                    "water": water / (co2 * 1000.0), "region": "IN", "basis": "BRSR FY 2025-26 site emissions / Scope 1",
                    "source_id": d["source_id"], "company": d["company"], "page": pages,
                    "quoted": {SPANS[k]: v for k, v in d["rows"].items()}}
    a, e = out["assembly"], out["electricity"]
    r = {k: _num(v) for k, v in BRSR["assembly"]["rows"].items()}
    co2 = r["scope1"] + r["scope2"]
    for k in POLLUTANTS[:3]:                                                   # A-IND-02
        a[k] = (r[k] + e[k] * r["scope2"]) / co2
    a["water"] = (r["water_kl"] + e["water"] * 1000.0 * r["scope2"]) / (co2 * 1000.0)
    a["basis"] = "BRSR FY 2025-26 site emissions + Scope 2 at the NTPC ratio, / (Scope 1 + Scope 2)"
    return out


def exiobase_ratios() -> dict[str, dict]:
    rows = {}
    with open(EXIO, newline="") as f:
        for r in csv.DictReader(f):
            rows[(r["region"], r["product"])] = r
    out = {}
    for cls, key in EXIO_CLASSES.items():
        r = rows.get(key)
        if r is None:
            raise IndicatorDataError(f"EXIOBASE has no {key}")
        co2 = float(r["co2_fossil_per_eur"])
        out[cls] = {k: float(r[f"{k}_per_eur"]) / co2 for k in POLLUTANTS} | {
            "water": float(r["water_blue_per_eur"]) / co2, "region": key[0], "product": key[1],
            "basis": "EXIOBASE 3 IOT 2024 cradle-to-gate intensity / fossil CO2", "source_id": "exiobase3"}
    return out


def characterisation(path: Path = ODS) -> dict:
    from python_calamine import CalamineWorkbook
    wb = CalamineWorkbook.from_path(str(path))
    flows = wb.get_sheet_by_name("flows").to_python()
    h = {k: i for i, k in enumerate(flows[0])}
    fl = {r[h["FLOW_uuid"]]: r for r in flows[1:]}
    cfs = wb.get_sheet_by_name("lciamethods_CF").to_python()
    c = {k: i for i, k in enumerate(cfs[0])}
    out = {k: {"method": m, "unit": u, "factors": {}} for k, (m, u) in METHODS.items()}
    for r in cfs[1:]:
        f = fl.get(r[c["FLOW_uuid"]])
        if f is None:
            continue
        m, loc, cf = r[c["LCIAMethod_name"]], r[c["LCIAMethod_location"]] or "", float(r[c["LCIAMethod_CF"]])
        name, cls = str(f[h["FLOW_name"]]).strip(), f[h["FLOW_class2"]]
        for key, (meth, _) in METHODS.items():
            if m != meth:
                continue
            if key in ("pm", "acidification") and cls == AIR and loc == "":
                for ours, efn in EF_FLOWS.items():
                    if name.lower() == efn.lower() and (key == "pm" or ours != "pm25"):
                        out[key]["factors"][ours] = {"cf": cf, "ef31_uuid": f[h["FLOW_uuid"]], "ef31_name": name}
            elif key == "water" and name == "water" and cls == "Renewable material resources from water":
                if loc in WATER_REGIONS or loc == "":
                    out[key]["factors"][loc or "default"] = {"cf": cf, "ef31_uuid": f[h["FLOW_uuid"]], "ef31_name": name}
            elif key == "resources" and loc == "" and name.lower() in ELEMENTS \
                    and cls == "Non-renewable element resources from ground":
                out[key]["factors"][name.lower()] = {"cf": cf, "ef31_uuid": f[h["FLOW_uuid"]], "ef31_name": name}
    need = {"pm": set(EF_FLOWS), "acidification": {"nox", "sox", "nh3"},
            "water": {*WATER_REGIONS, "default"}, "resources": set(ELEMENTS)}
    for k, req in need.items():
        if req - set(out[k]["factors"]):
            raise IndicatorDataError(f"EF 3.1 {k}: missing {sorted(req - set(out[k]['factors']))}")
    return out


def vehicle_operation(path: Path = G1) -> dict:
    """g per km from GREET1 'Vehicles' rows 79-90 (col 1 baseline gasoline car, col 5 dedicated CNG car)."""
    from ingestion.etl.greet import _sheet
    rows = _sheet(path, "Vehicles")
    if "Baseline Gasoline" not in str(rows[69][1]) or "Dedicated CNGV" not in str(rows[69][5]):
        raise IndicatorDataError("GREET1 Vehicles: column headers moved")
    labels = {"pm25_exhaust": "PM2.5: exhaust", "pm25_wear": "PM2.5: brake and tire wear", "sox": "SOx", "nox": "NOx"}
    out = {}
    for key, lab in labels.items():
        r = next(i for i in range(77, 95) if str(rows[i][0]).strip() == lab)
        out[key] = {"petrol": float(rows[r][1]) / MILE_KM, "cng": float(rows[r][5]) / MILE_KM,
                    "locator": f"GREET1 Vehicles row {r + 1} ({lab}), cols B and F, g/mile"}
    out["nox_bs6"] = {"petrol": BS6_NOX_G_KM, "cng": BS6_NOX_G_KM,
                      "locator": "ICCT (2016) India BS VI policy update, Fig. 2: M1 SI NOx 0.06 g/km"}
    return out


def build() -> dict:
    ratios = brsr_ratios() | exiobase_ratios()
    return {"characterisation": characterisation(), "ratios": ratios,
            "process_class": PROCESS_CLASS, "composition": COMPOSITION, "vehicle_operation": vehicle_operation(),
            "ttw": TTW, "fuel_class": {"petrol": "petrol", "ethanol": "ethanol", "cng": "natural-gas"},
            "logistics_class": {"oem_disclosure": "road", "inbound": "road", "outbound": "road",
                                "import_shipping": "sea"}}


def main() -> int:
    d = build()
    OUT.write_text(json.dumps(d, indent=1, sort_keys=True) + "\n")
    for k, r in sorted(d["ratios"].items()):
        print(f"{k:14s} {r['region']}  NOx {r['nox'] * 1000:6.2f}  SOx {r['sox'] * 1000:6.2f}  PM2.5 {r['pm25'] * 1000:6.3f}"
              f"  NH3 {r['nh3'] * 1000:6.3f} g/kg CO2   water {r['water'] * 1000:6.2f} L/kg CO2")
    print(f"-> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
