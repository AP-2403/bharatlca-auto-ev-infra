"""ETL connector: OEM BRSR (Business Responsibility & Sustainability Report) Principle 6 -> vehicle assembly per car.

Round 1 PDF Table 5, Manufacturing: "BRSR plant energy and emission intensities; unit-process models (2)".
§6 (N3): pdfplumber selects the BRSR Principle 6 energy and emissions tables; "if the quota runs out, a rule-based
table parser handles standard BRSR layouts". This module is that rule-based parser; the LLM path (N3) must agree
with it before a value is approved.

Per OEM (latest BRSR, SEBI BRSR Core: assured indicators):
  Principle 6 Q1  total energy consumed (GJ), energy intensity (GJ / vehicle manufactured)
  Principle 6 Q7  total Scope 1 and Scope 2 emissions (t CO2e), intensity (t CO2e / vehicle manufactured)
  production volume (vehicles manufactured) from the same report
Checks: energy / production and (Scope 1 + 2) / production must reproduce the two reported intensities
(triangulation inside the report, PDF Fig. 2), and the result must lie in a plausible assembly range.

  vehicle-assembly-<oem>-in-<year>   (Scope 1 + Scope 2) / vehicles manufactured, gap-filling level 1
  vehicle-assembly-in-avg-<year>     production-weighted average of the OEMs loaded; level 2 (Indian value adjusted
                                     in place) for OEMs without a BRSR (Honda Cars India is unlisted) or not loaded yet

Assumptions register:
  A-M-23  OEM plant gate (press, weld, paint, assembly, in-house powertrain machining) per vehicle = company
          Scope 1 + 2 / vehicles manufactured; one company average for all its models (no model allocation).
          Scope 1 + 2 is stored as CO2 (BRSR gives CO2e only, no gas split); upstream of fuels and electricity
          is not added (as A-M-10 for the grid).
  A-M-24  The press shop is inside the OEM boundary while 'steel' (A-M-12) also holds GREET stamping
          (~0.1 kg CO2e/kg steel): a small double count (<1 % of production GHG), kept as conservative.
  A-M-25  Supplier component manufacturing beyond material forming (Tier-1/2 machining, moulding) is not in Scope
          1 + 2; it is covered only as far as GREET material converting stages reach (N5 input-output closure).
  A-M-26  Tata Motors FY 2024-25: the BRSR is standalone TML = Commercial Vehicles only; cars (incl. Tigor EV) are
          made by the subsidiaries TMPVL and TPEML. The GRI ESG Databook in the same report covers TML + TMPVL +
          TPEML. Passenger-vehicle plant gate = (group - CV standalone) Scope 1 + 2 / (group - CV) vehicles; CV
          vehicles = BRSR (Scope 1 + 2) / reported intensity (BRSR gives no count), checked against the energy
          intensity. Scope 2 is market-based as reported (iRECs; as MSIL's BRSR); location-based is kept as
          sensitivity. Boundary/method differences between the two tables (fugitive refrigerant coverage) are
          small and lower the pedigree completeness score to 3.

Run:  python -m ingestion.etl.brsr      -> data/templates/brsr_assembly_in.json
"""
from __future__ import annotations

import json
import re
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "manufacturing"
OUT = ROOT / "data" / "templates" / "brsr_assembly_in.json"
PLAUSIBLE_T_PER_VEHICLE = (0.05, 1.5)       # t CO2e per car at the OEM plant gate
OEMS = {
    "msil": {"name": "Maruti Suzuki India Ltd", "file": "MSIL_IR_2025-26_HR_updated_1.pdf",
             "sha256": "b4319a11bf00c1649ad26e40f6d19374a014f29ef6c464eeb747087140299ced",
             "source_id": "msil-integrated-report-2025-26", "fy": "2025-26", "year": 2025,
             "production": r"high of ([\d,]+) units for the year"},
    "tml": {"name": "Tata Motors Ltd (passenger vehicles: TMPVL + TPEML)", "file": "tata-motor-IAR-2024-25.pdf",
            "sha256": "5e90978857f304a9f08b5eade121e14256756d4c8db0f87cf964f54d512ce360",
            "source_id": "tata-motors-integrated-report-2024-25", "fy": "2024-25", "year": 2024,
            "production": None,              # standalone BRSR (CV) gives no count: derived from intensity (A-M-26)
            "group": {"marker": "ESG Databook", "patterns": {
                "vehicles": r"Number of Vehicles produced Number ([\d,]+) ([\d,]+)",
                "energy_gj": r"Total energy consumed GJ ([\d,]+) ([\d,]+)",
                "energy_gj_per_vehicle": r"Intensity per vehicle GJ/vehicle ([\d.]+) ([\d.]+)",
                "scope1_t": r"Direct Scope 1 emissions\* tCO ?2?e ([\d,]+) ([\d,]+)",
                "scope2_t": r"Total Scope 2 emissions Market Based# tCO ?2? ([\d,]+) ([\d,]+)",
                "scope2_location_t": r"Location Based tCO ?2? ([\d,]+) ([\d,]+)",
                "scope1_t_per_vehicle": r"Total Scope 1 emission intensity in terms of physical output tCO ?2?e /vehicle ([\d.]+)",
                "scope2_t_per_vehicle": r"Total Scope 2 emission intensity in terms of physical output tCO ?2? /vehicle ([\d.]+)",
            }}},
}


class BrsrFormatError(RuntimeError):
    pass


def _num(s: str) -> float:
    return float(s.replace(",", ""))


@cache
def _pages(path: Path) -> tuple[str, ...]:
    import pdfplumber

    out = []
    with pdfplumber.open(path) as pdf:
        for p in pdf.pages:           # integrated reports run to ~600 pages: free each page's objects
            out.append(p.extract_text() or "")
            p.close()
    return tuple(out)


MARKER = r"PRINCIPLE 6|Principle 6: Businesses should respect"
PATTERNS = {   # BRSR Principle 6 rows (current FY, previous FY); MSIL and Tata layouts
    "energy_gj": r"Total energy consumed \(A\+B\+C\+D\+E\+F\)\*?(?: \(in GJ\))? ([\d,]+) ([\d,]+)",
    "energy_gj_per_vehicle": r"Energy intensity in terms of physical output \(GJ/ ?[Vv]ehicles? (?:[Mm]anufactured|produced)\) "
                             r"([\d.]+) ([\d.]+)",
    "scope1_t": r"Total Scope 1 emissions #? ?tCO ?2?e ([\d,]+) ([\d,]+)",
    "scope2_t": r"Total Scope 2 emissions (?:#+ )?tCO ?2?e? ([\d,]+) ([\d,]+)",
    "ghg_t_per_vehicle": r"emission intensity in terms of tCO ?2?e?/ ?([\d.]+) ([\d.]+)",
}
TOL = 0.006     # reported intensities are rounded to 2-3 decimals


def _off(x: float, reported: float) -> bool:
    """True if x does not reproduce the reported (rounded) intensity: 0.006 absolute or 0.3 % (a count derived from
    a 3-decimal intensity carries ~0.1 % rounding of its own)."""
    return abs(x - reported) > max(TOL, 0.003 * reported)


def _block(pages: tuple[str, ...], marker: str, patterns: dict, what: str) -> dict:
    hits: dict[str, tuple[int, re.Match]] = {}
    for i, t in enumerate(pages):
        if not hits and not re.search(marker, t):
            continue
        for k, pat in patterns.items():
            if k not in hits and (m := re.search(pat, t)):
                hits[k] = (i + 1, m)
        if len(hits) == len(patterns):
            break
    missing = set(patterns) - set(hits)
    if missing:
        raise BrsrFormatError(f"{what}: rows not found: {sorted(missing)}")
    v = {k: _num(m.group(1)) for k, (_, m) in hits.items()}
    v["pages"] = {k: p for k, (p, _) in hits.items()}
    v["spans"] = {k: m.group(0) for k, (_, m) in hits.items()}
    return v


def _passenger_by_difference(oem: str, pages: tuple[str, ...], cv: dict) -> dict:
    """A-M-26: group (ESG Databook) minus standalone CV BRSR = passenger-vehicle subsidiaries."""
    g = _block(pages, OEMS[oem]["group"]["marker"], OEMS[oem]["group"]["patterns"], f"{oem} ESG Databook")
    n = g["vehicles"]
    if (_off(g["energy_gj"] / n, g["energy_gj_per_vehicle"]) or _off(g["scope1_t"] / n, g["scope1_t_per_vehicle"])
            or _off(g["scope2_t"] / n, g["scope2_t_per_vehicle"])):
        raise BrsrFormatError(f"{oem}: ESG Databook intensities do not reproduce")
    npv = n - cv["vehicles"]
    s1, s2 = g["scope1_t"] - cv["scope1_t"], g["scope2_t"] - cv["scope2_t"]
    if min(npv, s1, s2) <= 0:
        raise BrsrFormatError(f"{oem}: group minus standalone is not positive")
    return {"group": g, "vehicles": npv, "scope1_t": s1, "scope2_t": s2, "energy_gj": g["energy_gj"] - cv["energy_gj"],
            "t_per_vehicle": (s1 + s2) / npv,
            # sensitivity, group level only (the CV BRSR gives no location-based Scope 2, so no PV split)
            "group_t_per_vehicle_market": (g["scope1_t"] + g["scope2_t"]) / n,
            "group_t_per_vehicle_location": (g["scope1_t"] + g["scope2_location_t"]) / n}


def read(oem: str) -> dict:
    cfg = OEMS[oem]
    pages = _pages(RAW / cfg["file"])
    v = _block(pages, MARKER, PATTERNS, f"{oem} BRSR Principle 6")
    ghg = v["scope1_t"] + v["scope2_t"]
    if cfg["production"]:
        prod = [(i + 1, m) for i, t in enumerate(pages) if (m := re.search(cfg["production"], t))]
        if not prod:
            raise BrsrFormatError(f"{oem}: production volume not found")
        v["vehicles"] = _num(prod[0][1].group(1))
        v["pages"]["vehicles"], v["spans"]["vehicles"] = prod[0][0], prod[0][1].group(0)
    else:   # count not stated: from the reported GHG intensity; the energy intensity stays an independent check
        v["vehicles"] = round(ghg / v["ghg_t_per_vehicle"])
        v["pages"]["vehicles"] = v["pages"]["ghg_t_per_vehicle"]
        v["spans"]["vehicles"] = f"derived: ({v['scope1_t']:,.0f} + {v['scope2_t']:,.0f}) t / {v['ghg_t_per_vehicle']} t"
    # triangulation inside the report: both reported intensities must follow from absolute values / production
    e = v["energy_gj"] / v["vehicles"]
    g = ghg / v["vehicles"]
    if _off(e, v["energy_gj_per_vehicle"]) or _off(g, v["ghg_t_per_vehicle"]):
        raise BrsrFormatError(f"{oem}: intensities do not reproduce ({e:.3f} GJ, {g:.3f} t per vehicle)")
    v["t_per_vehicle"] = g
    if cfg.get("group"):
        cv = v
        v = _passenger_by_difference(oem, pages, cv) | {"standalone": cv}
        g = v["group"]
        v["pages"] = cv["pages"] | {"group": ", ".join(str(n) for n in sorted(set(g["pages"].values())))}
        v["spans"] = cv["spans"] | {"group": f"{g['spans']['vehicles']} | {g['spans']['scope1_t']} | {g['spans']['scope2_t']}"}
        v["energy_gj_per_vehicle"], v["ghg_t_per_vehicle"] = v["energy_gj"] / v["vehicles"], v["t_per_vehicle"]
    if not PLAUSIBLE_T_PER_VEHICLE[0] <= v["t_per_vehicle"] <= PLAUSIBLE_T_PER_VEHICLE[1]:
        raise BrsrFormatError(f"{oem}: {v['t_per_vehicle']:.3f} t CO2e per vehicle outside the plausible assembly range")
    return v


def build_template(oems: tuple[str, ...] | None = None) -> tuple[dict, dict]:
    oems = oems or tuple(o for o, c in OEMS.items() if (RAW / c["file"]).exists())
    if not oems:
        raise BrsrFormatError("no BRSR report in data/raw/manufacturing")
    ped = {"reliability": 1, "completeness": 2, "temporal": 1, "geographic": 1, "technological": 2}
    ped_avg = {"reliability": 1, "completeness": 2, "temporal": 1, "geographic": 1, "technological": 3}
    procs, sources, info = [], [], {}
    for o in oems:
        cfg, v = OEMS[o], read(o)
        info[o] = v
        sources.append({"id": cfg["source_id"], "title": f"{cfg['name']} Integrated Annual Report FY {cfg['fy']} (BRSR)",
                        "publisher": cfg["name"], "year": cfg["year"] + 1, "tier": 2, "licence": "public-disclosure",
                        "sha256": cfg["sha256"], "notes": "BRSR Principle 6, BRSR Core (assured)"})
        span = (f"{v['spans']['scope1_t']} | {v['spans']['scope2_t']} | {v['spans']['vehicles']} | "
                f"{v['spans']['ghg_t_per_vehicle']}" + (f" || group: {v['spans']['group']}" if "group" in v["spans"] else ""))
        pg = ", ".join(dict.fromkeys(str(x) for x in (v["pages"]["scope1_t"], v["pages"]["vehicles"])))
        pg += f"; group (ESG Databook): {v['pages']['group']}" if "group" in v["pages"] else ""
        o_ped = ped | ({"completeness": 3} if "group" in v else {})
        procs.append({
            "id": f"vehicle-assembly-{o}-in-{cfg['year']}",
            "name": f"Car manufacturing at the OEM plant gate, {cfg['name']}, FY {cfg['fy']} (BRSR Scope 1 + 2)",
            "reference_flow_id": "vehicle-assembly", "reference_amount": 1, "reference_unit": "item",
            "state_code": "IN", "year": cfg["year"], "tech_route": "OEM company average (A-M-23)" + (", PV by difference (A-M-26)" if "group" in v else ""), "gapfill_level": 1,
            "exchanges": [{"flow_id": "co2-fossil-air", "direction": "output", "amount": round(v["t_per_vehicle"], 6),
                           "unit": "t", "pedigree": o_ped,
                           "provenance": {"source_id": cfg["source_id"], "page": pg,
                                          "table_ref": "BRSR Principle 6 Q7 (Scope 1, Scope 2); production volume"
                                                       + ("; ESG Databook (group) minus BRSR (A-M-26)" if "group" in v else ""),
                                          "quoted_span": span}}]})
    n = sum(info[o]["vehicles"] for o in oems)
    avg = sum(info[o]["t_per_vehicle"] * info[o]["vehicles"] for o in oems) / n
    year = max(OEMS[o]["year"] for o in oems)
    procs.append({
        "id": f"vehicle-assembly-in-avg-{year}",
        "name": f"Car manufacturing at the OEM plant gate, Indian OEM production-weighted average ({', '.join(oems)})",
        "reference_flow_id": "vehicle-assembly", "reference_amount": 1, "reference_unit": "item",
        "state_code": "IN", "year": year, "tech_route": "Indian OEM average (gap-filling level 2)", "gapfill_level": 2,
        "exchanges": [{"flow_id": "co2-fossil-air", "direction": "output", "amount": round(avg, 6), "unit": "t",
                       "pedigree": ped_avg,
                       "provenance": {"source_id": OEMS[oems[0]]["source_id"], "table_ref": "BRSR Principle 6 Q7",
                                      "quoted_span": "production-weighted: " + "; ".join(
                                          f"{o} {info[o]['t_per_vehicle']:.4f} t x {info[o]['vehicles']:,.0f}"
                                          for o in oems)}}]})
    info["avg"] = {"t_per_vehicle": avg, "vehicles": n, "oems": oems}
    flows = [{"id": "vehicle-assembly", "name": "Vehicle assembly (one car)", "kind": "technosphere", "unit": "item"},
             {"id": "co2-fossil-air", "name": "Carbon dioxide, fossil", "kind": "elementary", "unit": "kg",
              "category": "air/unspecified"}]
    return {"template_version": "1.0", "submitter": "etl:ingestion.etl.brsr", "sources": sources,
            "flows": flows, "processes": procs}, info


def main() -> int:
    from ingestion.etl.cea_baseline import sha256
    from integration.validate import check_process_payload

    for o, c in OEMS.items():
        p = RAW / c["file"]
        print(f"{o}: {p.name if p.exists() else 'MISSING'}" + (f", sha256 {'OK' if sha256(p) == c['sha256'] else 'CHANGED'}"
                                                              if p.exists() else ""))
    t, info = build_template()
    bad = [c for c in check_process_payload(t) if not c["passed"]]
    if bad:
        print(bad)
        return 1
    for o in info["avg"]["oems"]:
        v = info[o]
        print(f"{o}: {v['vehicles']:,.0f} vehicles, {v['energy_gj'] / v['vehicles']:.2f} GJ and "
              f"{v['t_per_vehicle'] * 1000:.0f} kg CO2e (Scope 1+2) per vehicle; reported {v['energy_gj_per_vehicle']:.2f} GJ, "
              f"{v['ghg_t_per_vehicle']:.3f} t  (pages {v['pages']['scope1_t']}, {v['pages']['vehicles']})")
        if "group" in v:
            cv = v["standalone"]
            print(f"     CV standalone BRSR {cv['vehicles']:,.0f} vehicles, {cv['t_per_vehicle'] * 1000:.0f} kg; group "
                  f"{v['group']['vehicles']:,.0f} at {v['group_t_per_vehicle_market'] * 1000:.0f} kg (market-based Scope 2), "
                  f"{v['group_t_per_vehicle_location'] * 1000:.0f} kg (location-based, sensitivity)")
    print(f"Indian OEM average: {info['avg']['t_per_vehicle'] * 1000:.0f} kg CO2e per vehicle")
    OUT.write_text(json.dumps(t, indent=2) + "\n")
    print(f"-> {OUT.relative_to(ROOT)}: {len(t['processes'])} processes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
