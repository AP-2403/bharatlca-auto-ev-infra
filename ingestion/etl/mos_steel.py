"""ETL connector: Ministry of Steel, "Greening the Steel Sector in India: Roadmap and Action Plan" (2024).

data/raw/materials/MoS_Greening_Steel_Roadmap_2024.pdf        source 'mos-greening-steel-roadmap-2024'

Read:
  Table 1.7 (p. 52)   CO2 emission intensity of crude steel by process route, 2023-24 (t CO2 / t crude steel),
                      as ranges, plus the national average (2.54).
  Table 1.2(b) (p.45) feed-iron mix of each steelmaking route (BOF, IF, EAF).
  Figure 1.8 (p. 44)  crude steel production by route FY 2023-24: BOF 61.61 / EAF 31.6 / IF 51.1 Mt
                      (doughnut labels; assignment to routes read from the rendered chart, checked by sum).

Output: a filled PROCESS TEMPLATE (contracts/templates/process.schema.json, frozen Day 1) with one unit
process per route ("steel by route", Round 1 PDF Table 4), written to data/templates/steel_routes_mos2024.json
and loaded like any other submission (ingestion/templates_loader.py).

Uncertainty: the Table 1.7 range is taken as the 95% interval of a lognormal around the midpoint, i.e.
basic uncertainty U_b = sqrt(high/low) (squared-GSD convention of integration/pedigree.py); pedigree
scores add the data-quality part.

Assumptions register:
  A-M-01  Table 1.7 values are CO2 only and treated as cradle-to-crude-steel incl. captive power and
          agglomeration/coke; the report does not state the boundary per route -> reliability 2, completeness 3.
          CH4/N2O and iron-ore mining are not included (flagged for N4).
  A-M-02  Indian EAF route = blend of route values by its feed mix (Table 1.2(b): hot metal 49 %, coal DRI
          28 %, gas DRI 11 %, scrap 13 %); hot metal ~ BF-BOF, coal DRI ~ coal DRI-IF. Used only for the
          national-average check (2.54), not as a separate process.
  A-M-03  Automotive flat steel in India comes from integrated BF-BOF plants -> BF-BOF is the default route
          for car body steel; others are scenario switches (CS-C).
  A-M-27  Conflicting source for the BF-BOF route (Round 1 PDF §5, integration/conflicts.py): Steel Authority of
          India's BRSR 2025-26, Principle 6 question 7 (p. 37), reports 3.01 t CO2e per tonne of crude steel for
          FY 2024-25 (Scope 1 + Scope 2). It is kept beside the Ministry's 2.20-2.60 as a second value of the same
          exchange, read from the verified gold set (curation/gold/gold.csv). SAIL makes nearly all its steel in
          integrated BF-BOF plants, but the figure is one company's, is CO2e with purchased power, and covers its
          special steel plants, mines and townships -> completeness 4, technological 3 (reliability 2, temporal 1,
          geographic 1). The Ministry value has the better mean score and stays the one used; the spread between the
          two widens the uncertainty of BF-BOF steel (A-INT-02). The amount is not changed.

Run:  python -m ingestion.etl.mos_steel
"""
from __future__ import annotations

import json
import math
import re
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PDF = ROOT / "data" / "raw" / "materials" / "MoS_Greening_Steel_Roadmap_2024.pdf"
SHA256 = "feaa0b01dd65c1cc746b7773d8c4a54fa7e91b79716441cac0a876aba10e913d"
SOURCE_ID = "mos-greening-steel-roadmap-2024"
OUT = ROOT / "data" / "templates" / "steel_routes_mos2024.json"
GOLD = ROOT / "curation" / "gold" / "gold.csv"
# the second value of the BF-BOF route (A-M-27): which gold row, and the words on the page that carry it
SAIL = {"source_id": "sail-brsr-2025-26", "quantity": "ghg_intensity_physical", "period": "2024-25",
        "table_ref": "Principle 6, Essential Indicator 7", "quoted_span": "Tonne of Crude Steel 3.0005 3.01",
        "pedigree": {"reliability": 2, "completeness": 4, "temporal": 1, "geographic": 1, "technological": 3}}

ROUTES = {   # Table 1.7 label (start) -> process id suffix, tech_route
    "Coal-based DRI": ("coal-dri-if", "coal DRI-IF"),
    "SynGas": ("syngas-dri-eaf", "syngas DRI-EAF"),
    "BF – BOF": ("bf-bof", "BF-BOF"),
    "Natural Gas-based DRI": ("gas-dri-eaf", "gas DRI-EAF"),
    "100% Scrap": ("scrap-eaf", "scrap EAF"),
}
PRODUCTION_MT = {"BF-BOF": 61.61, "EAF": 31.6, "IF": 51.1}      # Figure 1.8, FY 2023-24
EAF_FEED = {"bf-bof": 0.49, "coal-dri-if": 0.28, "gas-dri-eaf": 0.11, "scrap-eaf": 0.13}   # Table 1.2(b)


class MoSFormatError(RuntimeError):
    pass


WINDOW = range(40, 60)     # 0-based page indices searched (Chapter 1); the PDF is 436 pages / 67 MB


@cache
def _pages() -> dict[int, str]:
    """Text of pages in WINDOW only, keyed by 1-based page number (whole-document extraction runs out of memory)."""
    import pdfplumber

    out = {}
    with pdfplumber.open(PDF) as pdf:
        for i in WINDOW:
            page = pdf.pages[i]
            out[i + 1] = page.extract_text() or ""
            page.flush_cache()
    return out


def read_route_intensities() -> tuple[dict[str, dict], float, int]:
    """{route_key: {low, high, mid, tech_route, label}}, national average, page number."""
    pages = _pages()
    pno = next((n for n, t in pages.items() if "Table 1.7: Emission Intensity of crude steel" in t), None)
    if pno is None:
        raise MoSFormatError("Table 1.7 not found")
    text = pages[pno]
    out = {}
    for line in text.splitlines():
        m = re.match(r"^\d\s+(.+?)\s+(\d\.\d{2})\s*-\s*(\d\.\d{2})\s*$", line.strip())
        if not m:
            continue
        key = next((v for k, v in ROUTES.items() if m.group(1).startswith(k)), None)
        if key is None:
            raise MoSFormatError(f"Table 1.7: unknown route {m.group(1)!r}")
        lo, hi = float(m.group(2)), float(m.group(3))
        out[key[0]] = {"low": lo, "high": hi, "mid": (lo + hi) / 2, "tech_route": key[1], "label": line.strip()}
    if len(out) != len(ROUTES):
        raise MoSFormatError(f"Table 1.7: parsed {sorted(out)}")
    m = re.search(r"Average emission intensity of steel production in India\s+(\d\.\d{2})", text)
    if not m:
        raise MoSFormatError("Table 1.7: national average not found")
    return out, float(m.group(1)), pno


def check_production_labels() -> None:
    t = _pages()[44]
    if "Figure 1.8" not in t:
        raise MoSFormatError("Figure 1.8 not on p. 44")
    for v in PRODUCTION_MT.values():
        if f"{v}, " not in t:
            raise MoSFormatError(f"Figure 1.8: label {v} not on p. 44")
    if abs(sum(PRODUCTION_MT.values()) - 144.3) > 0.05:
        raise MoSFormatError("Figure 1.8: route production does not sum to 144.3 Mt")


def national_average(r: dict[str, dict]) -> float:
    """Production-weighted average from the route values (A-M-02), for the check against Table 1.7."""
    eaf = sum(w * r[k]["mid"] for k, w in EAF_FEED.items()) / sum(EAF_FEED.values())
    p = PRODUCTION_MT
    return (p["BF-BOF"] * r["bf-bof"]["mid"] + p["IF"] * r["coal-dri-if"]["mid"] + p["EAF"] * eaf) / sum(p.values())


def sail_candidate() -> tuple[dict, dict]:
    """The SAIL value as a candidate of the BF-BOF exchange, and its entry for the template's sources (A-M-27)."""
    import csv

    with GOLD.open() as f:
        rows = [r for r in csv.DictReader(f) if r["source_id"] == SAIL["source_id"] and r["quantity"] == SAIL["quantity"]
                and r["period"] == SAIL["period"] and r["value"]]
    if len(rows) != 1 or rows[0]["unit"] != "tCO2e/tonne":
        raise MoSFormatError(f"gold.csv: expected one verified {SAIL['quantity']} {SAIL['period']} of {SAIL['source_id']} in tCO2e/tonne")
    g = rows[0]
    cand = {"amount": float(g["value"]), "unit": "t", "pedigree": SAIL["pedigree"],
            "provenance": {"source_id": SAIL["source_id"], "page": g["page"], "table_ref": SAIL["table_ref"],
                           "quoted_span": SAIL["quoted_span"]}}
    src = {"id": SAIL["source_id"], "title": "Steel Authority of India Ltd Business Responsibility & Sustainability Report 2025-26",
           "publisher": "Steel Authority of India Ltd", "year": 2026, "tier": 2, "licence": "public-disclosure",
           "sha256": g["doc_sha256"],
           "notes": "Scope 1 + 2 intensity per tonne of crude steel, FY 2024-25; second value of the BF-BOF route (A-M-27)"}
    return cand, src


def build_template() -> dict:
    routes, avg, pno = read_route_intensities()
    check_production_labels()
    ped = {"reliability": 2, "completeness": 3, "temporal": 1, "geographic": 1, "technological": 2}
    cand, sail_source = sail_candidate()
    procs = []
    for key, r in routes.items():
        procs.append({
            "id": f"steel-crude-{key}-in-2023",
            "name": f"Crude steel, {r['tech_route']} route, India average, FY 2023-24",
            "reference_flow_id": "steel-crude", "reference_amount": 1, "reference_unit": "t",
            "state_code": "IN", "year": 2023, "tech_route": r["tech_route"], "gapfill_level": 1,
            "exchanges": [{
                "flow_id": "co2-fossil-air", "direction": "output", "amount": round(r["mid"], 4), "unit": "t",
                "basic_uncertainty": round(math.sqrt(r["high"] / r["low"]), 4),
                "pedigree": ped,
                "provenance": {"source_id": SOURCE_ID, "page": str(pno), "table_ref": "Table 1.7",
                               "quoted_span": r["label"]},
                **({"candidates": [cand]} if key == "bf-bof" else {}),
            }],
        })
    return {
        "template_version": "1.0",
        "submitter": "etl:ingestion.etl.mos_steel",
        "sources": [{"id": SOURCE_ID, "title": "Greening the Steel Sector in India: Roadmap and Action Plan",
                     "publisher": "Ministry of Steel, Government of India", "year": 2024, "tier": 1,
                     "licence": "public-gov-publication", "sha256": SHA256,
                     "notes": f"Table 1.7 national average {avg} tCO2/tcs; route values are range midpoints"},
                    sail_source],
        "flows": [
            {"id": "steel-crude", "name": "Steel, crude (liquid steel cast)", "kind": "technosphere", "unit": "kg"},
            {"id": "co2-fossil-air", "name": "Carbon dioxide, fossil", "kind": "elementary", "unit": "kg",
             "category": "air/unspecified"},
        ],
        "processes": procs,
    }


def main() -> int:
    from ingestion.etl.cea_baseline import sha256
    from integration.validate import check_process_payload

    print(f"{PDF.name}: sha256 {'OK' if sha256(PDF) == SHA256 else 'CHANGED'}")
    routes, avg, _ = read_route_intensities()
    for r in routes.values():
        print(f"  {r['tech_route']:16s} {r['low']:.2f}-{r['high']:.2f}  mid {r['mid']:.2f} t CO2/tcs")
    print(f"national average: rebuilt {national_average(routes):.3f} vs Table 1.7 {avg}")
    t = build_template()
    bad = [c for c in check_process_payload(t) if not c["passed"]]
    if bad:
        print(bad)
        return 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(t, indent=2) + "\n")
    print(f"-> {OUT.relative_to(ROOT)}: {len(t['processes'])} processes, all integration checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
