"""Aluminium, India, FY 2023-24: primary (refining + smelting on captive coal power) and secondary.
Round 1 PDF Table 4 'primary and secondary aluminium' (Full); Table 3 N2 'captive coal in metals'; N6 CCTS.

Builds a filled PROCESS TEMPLATE (frozen contract) of linked unit processes:

  electricity, aluminium industry mix   1 MWh  -> CO2  EF_elec,Al    fuels/captive_power.py (CEA GR Table 5.5 + v22)
  alumina, Bayer refining               1 t    -> CO2  GEI_ref       CCTS G.S.R. 739(E), refinery, output-weighted
  aluminium, primary, liquid/ingot      1 t    <- alumina 1.93 t, electricity SEC MWh
                                               -> CO2 anode 1.53 t, CF4 (PFC 0.27 t CO2e)
  aluminium, secondary ingot            1 t    -> CO2  GEI_sec       CCTS G.S.R. 25(E), secondary, output-weighted

Smelter electricity is not published per plant; it is CALIBRATED so the smelting unit process reproduces the
CCTS output-weighted smelter GEI (scope 1+2, gate-to-gate):
      SEC = (GEI_smelter - anode - PFC) / EF_elec,Al                       (A-M-04)
and must pass the Round 1 Fig. 2 plausibility check (12.5-16 kWh/kg). Anode and PFC: LSE Grantham (2026)
citing Sharma et al. (2025).

Cross-check (triangulation, PDF §5 '>=2 sources or flag'): cradle-to-gate result vs LSE 19.6 t CO2e/t
(refining + smelting incl. anode and PFC, scope 1+2) and NITI Aayog 2026 '18-24 / ~20-21'.

Assumptions register:
  A-M-04  Smelter SEC calibrated to CCTS GEI (see above).
  A-M-05  1.93 t alumina per t aluminium (stoichiometric 1.889 + ~2 % handling loss); LSE implies ~2.0.
  A-M-06  PFC reported as CO2e (0.27 t/t) stored as CF4-equivalent mass (0.27 / 7380 t CF4).
  A-M-07  Bauxite mining and casting/rolling excluded here (outside LSE and CCTS boundary) -> N4 gap.
  A-M-08  Secondary ingot: scrap enters burden-free (cut-off); CCTS remelting GEI includes its electricity.
          Much Indian 'secondary' output is remelting of primary ingot (LSE note 3) -> recycled-content
          scenarios use this process only for genuine scrap.

Run:  python -m ingestion.etl.aluminium      -> data/templates/aluminium_in_2023.json
"""
from __future__ import annotations

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LSE_PDF = ROOT / "data" / "raw" / "materials" / "LSE_Decarbonising_Aluminium_India_2026.pdf"
LSE_SHA256 = "da8db6575dacabce509ca8742ad82f1da4ffe1a66ac007edbdc537e3fd22c7cf"
OUT = ROOT / "data" / "templates" / "aluminium_in_2023.json"

ANODE_T_CO2 = 1.53          # LSE p.4 (Sharma et al. 2025)
PFC_T_CO2E = 0.27           # LSE p.4
GWP_CF4 = 7380.0            # IPCC AR6 (db/seed/cf_ipcc_ar6_gwp100.csv)
ALUMINA_PER_AL = 1.93       # A-M-05
LSE_TOTAL = 19.6            # LSE Table 1
SEC_RANGE = (12.5, 16.0)    # Round 1 PDF Fig. 2


def inputs() -> dict:
    from fuels import captive_power
    from ingestion.etl import ccts

    df = ccts.read_all()
    sm = ccts.summary(df)
    cap = captive_power.build().loc["Aluminium"]
    ref = sm.loc[("aluminium", "refinery", "notified")]
    smel = sm.loc[("aluminium", "smelter", "notified")]
    sec = sm.loc[("aluminium", "secondary aluminium", "notified")]
    ef = float(cap["ef_electricity"])
    sec_mwh = (smel["gei_wmean"] - ANODE_T_CO2 - PFC_T_CO2E) / ef
    return {"ef_elec": ef, "captive_share": float(cap["captive_share"]),
            "gei_ref": float(ref["gei_wmean"]), "ref_p10": float(ref["gei_p10"]), "ref_p90": float(ref["gei_p90"]),
            "gei_smelter": float(smel["gei_wmean"]), "sm_p10": float(smel["gei_p10"]), "sm_p90": float(smel["gei_p90"]),
            "gei_sec": float(sec["gei_wmean"]), "sec_p10": float(sec["gei_p10"]), "sec_p90": float(sec["gei_p90"]),
            "sec_mwh_per_t": float(sec_mwh)}


def cradle_to_gate(v: dict) -> float:
    return ALUMINA_PER_AL * v["gei_ref"] + v["sec_mwh_per_t"] * v["ef_elec"] + ANODE_T_CO2 + PFC_T_CO2E


def _ub(lo: float, hi: float) -> float:
    return round(math.sqrt(hi / lo), 4)


def build_template(v: dict | None = None) -> dict:
    from ingestion.etl import ccts

    v = inputs() if v is None else v
    p1 = {"reliability": 2, "completeness": 2, "temporal": 1, "geographic": 1, "technological": 2}
    p_der = {"reliability": 3, "completeness": 3, "temporal": 1, "geographic": 1, "technological": 2}
    lse = {"reliability": 2, "completeness": 3, "temporal": 2, "geographic": 1, "technological": 2}
    sid739, sid25 = ccts.DOCS["CCTS_GEI_Rules_GSR739E_2025-10-08.pdf"][0], ccts.DOCS["CCTS_GEI_Amendment_GSR25E_2026-01-13.pdf"][0]
    co2 = "co2-fossil-air"
    procs = [
        {"id": "electricity-aluminium-industry-in-2023",
         "name": "Electricity, aluminium industry supply mix (captive coal + grid), India, FY 2023-24",
         "reference_flow_id": "electricity-medium-voltage", "reference_amount": 1, "reference_unit": "MWh",
         "state_code": "IN", "year": 2023, "tech_route": "captive coal CPP + grid", "gapfill_level": 1,
         "exchanges": [{"flow_id": co2, "direction": "output", "amount": round(v["ef_elec"], 4), "unit": "t",
                        "pedigree": p1,
                        "provenance": {"source_id": "cea-general-review-2025", "page": "91-92", "table_ref": "Table 5.5",
                                       "quoted_span": f"Aluminium: self-consumed 46098.77 of 52316.70 GWh "
                                                      f"(captive share {v['captive_share']:.3f}); fuels/captive_power.py"}}]},
        {"id": "alumina-bayer-in-2023", "name": "Alumina, Bayer refining, India, FY 2023-24 (CCTS output-weighted)",
         "reference_flow_id": "alumina", "reference_amount": 1, "reference_unit": "t",
         "state_code": "IN", "year": 2023, "tech_route": "Bayer", "gapfill_level": 1,
         "exchanges": [{"flow_id": co2, "direction": "output", "amount": round(v["gei_ref"], 4), "unit": "t",
                        "basic_uncertainty": _ub(v["ref_p10"], v["ref_p90"]), "pedigree": p1,
                        "provenance": {"source_id": sid739, "table_ref": "Schedule Table 1, Sub-Sector - Refinery",
                                       "quoted_span": "Baseline GHG Emission Intensity 2023-24, 5 refineries, output-weighted"}}]},
        {"id": "aluminium-primary-in-2023", "name": "Aluminium, primary, liquid, India, FY 2023-24",
         "reference_flow_id": "aluminium-primary-ingot", "reference_amount": 1, "reference_unit": "t",
         "state_code": "IN", "year": 2023, "tech_route": "Hall-Heroult, prebake, captive coal", "gapfill_level": 2,
         "exchanges": [
             {"flow_id": "alumina", "direction": "input", "amount": ALUMINA_PER_AL, "unit": "t",
              "provider_process_id": "alumina-bayer-in-2023", "basic_uncertainty": 1.02,
              "pedigree": {"reliability": 2, "completeness": 1, "temporal": 1, "geographic": 2, "technological": 1},
              "provenance": {"source_id": "lse-aluminium-india-2026", "page": "4",
                             "quoted_span": "A-M-05: stoichiometric 1.889 t Al2O3/t Al + ~2% loss; LSE refining ~2.0 tCO2e/t Al"}},
             {"flow_id": "electricity-medium-voltage", "direction": "input", "amount": round(v["sec_mwh_per_t"], 3),
              "unit": "MWh", "provider_process_id": "electricity-aluminium-industry-in-2023",
              "basic_uncertainty": _ub(v["sm_p10"], v["sm_p90"]), "pedigree": p_der,
              "provenance": {"source_id": sid739, "table_ref": "Schedule Table 1, Sub-sector - smelter",
                             "quoted_span": f"A-M-04: (GEI {v['gei_smelter']:.3f} - anode {ANODE_T_CO2} - PFC "
                                            f"{PFC_T_CO2E}) / EF_elec {v['ef_elec']:.3f}"}},
             {"flow_id": co2, "direction": "output", "amount": ANODE_T_CO2, "unit": "t", "pedigree": lse,
              "provenance": {"source_id": "lse-aluminium-india-2026", "page": "4",
                             "quoted_span": "Direct process emissions from anode consumption (~1.53 tCO2/t Al)"}},
             {"flow_id": "cf4-air", "direction": "output", "amount": round(PFC_T_CO2E / GWP_CF4 * 1000, 4), "unit": "kg",
              "pedigree": lse,
              "provenance": {"source_id": "lse-aluminium-india-2026", "page": "4",
                             "quoted_span": "perfluorocarbons (~0.27 tCO2e/t Al); A-M-06 as CF4-equivalent"}},
         ]},
        {"id": "aluminium-secondary-in-2023", "name": "Aluminium, secondary ingot from scrap, India, FY 2023-24",
         "reference_flow_id": "aluminium-secondary-ingot", "reference_amount": 1, "reference_unit": "t",
         "state_code": "IN", "year": 2023, "tech_route": "remelting (cut-off)", "gapfill_level": 1,
         "exchanges": [{"flow_id": co2, "direction": "output", "amount": round(v["gei_sec"], 4), "unit": "t",
                        "basic_uncertainty": _ub(v["sec_p10"], v["sec_p90"]), "pedigree": p1,
                        "provenance": {"source_id": sid25, "table_ref": "Sector: Aluminium, Sub-Sector - Secondary Aluminium",
                                       "quoted_span": "Baseline GHG Emission Intensity 2023-24, 3 plants, output-weighted"}}]},
    ]
    flows = [
        {"id": "electricity-medium-voltage", "name": "Electricity, medium voltage", "kind": "technosphere", "unit": "kWh"},
        {"id": "alumina", "name": "Aluminium oxide (alumina)", "kind": "technosphere", "unit": "kg"},
        {"id": "aluminium-primary-ingot", "name": "Aluminium, primary, liquid", "kind": "technosphere", "unit": "kg"},
        {"id": "aluminium-secondary-ingot", "name": "Aluminium, secondary ingot", "kind": "technosphere", "unit": "kg"},
        {"id": "co2-fossil-air", "name": "Carbon dioxide, fossil", "kind": "elementary", "unit": "kg", "category": "air/unspecified"},
        {"id": "cf4-air", "name": "Tetrafluoromethane (CF4)", "kind": "elementary", "unit": "kg", "category": "air/unspecified"},
    ]
    sources = [
        {"id": "lse-aluminium-india-2026", "title": "Decarbonising the aluminium sector in India: implications of the CCTS (policy brief)",
         "publisher": "Grantham Research Institute, LSE", "year": 2026, "tier": 2, "licence": "citation-only",
         "sha256": LSE_SHA256, "url": "https://www.lse.ac.uk/granthaminstitute/wp-content/uploads/2026/08/Decarbonising-the-aluminium-sector-in-India.pdf"},
        {"id": sid739, "title": "GHG Emission Intensity Target Rules 2025 (G.S.R. 739(E))", "publisher": "MoEFCC",
         "year": 2025, "tier": 1, "licence": "public-gov-publication",
         "sha256": ccts.DOCS["CCTS_GEI_Rules_GSR739E_2025-10-08.pdf"][2]},
        {"id": sid25, "title": "GHG Emission Intensity Target (Amendment) Rules (G.S.R. 25(E))", "publisher": "MoEFCC",
         "year": 2026, "tier": 1, "licence": "public-gov-publication",
         "sha256": ccts.DOCS["CCTS_GEI_Amendment_GSR25E_2026-01-13.pdf"][2]},
        {"id": "cea-general-review-2025", "title": "All India Electricity Statistics, General Review 2025",
         "publisher": "Central Electricity Authority", "year": 2025, "tier": 1, "licence": "public-gov-publication"},
    ]
    return {"template_version": "1.0", "submitter": "etl:ingestion.etl.aluminium",
            "sources": sources, "flows": flows, "processes": procs}


def main() -> int:
    from ingestion.etl.cea_baseline import sha256
    from integration.validate import check_process_payload

    print(f"{LSE_PDF.name}: sha256 {'OK' if sha256(LSE_PDF) == LSE_SHA256 else 'CHANGED'}")
    v = inputs()
    kwh = v["sec_mwh_per_t"]
    print(f"EF electricity (Al industry) {v['ef_elec']:.3f} t/MWh; refinery {v['gei_ref']:.3f} t/t alumina; "
          f"smelter GEI {v['gei_smelter']:.3f}; secondary {v['gei_sec']:.3f}")
    print(f"calibrated smelter SEC {kwh:.2f} kWh/kg (Fig. 2 range {SEC_RANGE[0]}-{SEC_RANGE[1]})")
    c2g = cradle_to_gate(v)
    print(f"primary aluminium cradle-to-gate (excl. mining) {c2g:.2f} t CO2e/t vs LSE {LSE_TOTAL} "
          f"({c2g / LSE_TOTAL - 1:+.1%}); NITI 18-24")
    t = build_template(v)
    bad = [c for c in check_process_payload(t) if not c["passed"]]
    if bad:
        print(bad)
        return 1
    OUT.write_text(json.dumps(t, indent=2) + "\n")
    print(f"-> {OUT.relative_to(ROOT)}: {len(t['processes'])} processes, all integration checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
