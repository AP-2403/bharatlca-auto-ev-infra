"""ETL connector: EF 3.1 reference package (European Commission JRC, EPLCA) -> elementary-flow UUIDs and the
EF 3.1 climate-change factors for the flows BharatLCA-Auto uses.

Round 1 PDF Table 5 / §6.2 "Reference data: EF 3.1 characterisation factors"; checklist: "EF 3.1 flow UUIDs in the
openLCA export". Reads data/raw/ef31/EF-LCIAMethod_CF(EF-v3.1).ods (sheets 'flows' and 'lciamethods_CF').

  - every elementary flow of ours is matched by CAS number, EF name and compartment "Emissions to air, unspecified"
  - its EF 3.1 UUID goes into the openLCA export (exports/openlca.py, A-X-01), so openLCA merges the flows with the
    EF 3.1 reference list and its LCIA methods apply directly
  - the EF 3.1 'Climate change' factor is compared with our IPCC AR6 GWP100 (db/seed/cf_ipcc_ar6_gwp100.csv)

Writes data/processed/ef31_flows.json (committed, so the export works without the 22 MB source file).

Assumptions register:
  A-EF-01  Our air emissions are not split by stack height or population density: they map to EF 3.1 "Emissions to
           air, unspecified". Fossil CH4 maps to "methane (fossil)", non-fossil CH4 to "methane (biogenic)",
           land-use-change CO2 to "carbon dioxide (land use change)".
  A-EF-02  GWP100 stays IPCC AR6 (as GREET 2025 and the Round 1 PDF); where EF 3.1's climate-change factor differs
           the difference is reported (validation report), not silently replaced.

Run:  python -m ingestion.etl.ef31
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ODS = ROOT / "data" / "raw" / "ef31" / "EF-LCIAMethod_CF(EF-v3.1).ods"
OUT = ROOT / "data" / "processed" / "ef31_flows.json"
GWP = ROOT / "db" / "seed" / "cf_ipcc_ar6_gwp100.csv"
COMPARTMENT = "Emissions to air, unspecified"
CLIMATE = "Climate change"

OURS = {   # our flow id -> (CAS, EF 3.1 flow name)          A-EF-01
    "co2-fossil-air": ("124-38-9", "carbon dioxide (fossil)"),
    "co2-luc-air": ("124-38-9", "carbon dioxide (land use change)"),
    "ch4-fossil-air": ("74-82-8", "methane (fossil)"),
    "ch4-biogenic-air": ("74-82-8", "methane (biogenic)"),
    "n2o-air": ("10024-97-2", "nitrous oxide"),
    "sf6-air": ("2551-62-4", "sulphur hexafluoride"),
    "cf4-air": ("75-73-0", "fc-14"),
    "c2f6-air": ("76-16-4", "hfc-116"),
    "hfc134a-air": ("811-97-2", "hfc-134a"),
}


class Ef31Error(RuntimeError):
    pass


def build(path: Path = ODS) -> dict:
    from python_calamine import CalamineWorkbook

    from ingestion.etl.cea_baseline import sha256
    wb = CalamineWorkbook.from_path(str(path))
    flows = wb.get_sheet_by_name("flows").to_python()
    h = {k: i for i, k in enumerate(flows[0])}
    air = {}
    for r in flows[1:]:
        if r[h["FLOW_class2"]] == COMPARTMENT:
            air.setdefault((str(r[h["FLOW_casnumber"]]).strip(), str(r[h["FLOW_name"]]).strip().lower()), r)
    cfs = wb.get_sheet_by_name("lciamethods_CF").to_python()
    c = {k: i for i, k in enumerate(cfs[0])}
    climate = {r[c["FLOW_uuid"]]: float(r[c["LCIAMethod_CF"]]) for r in cfs[1:]
               if r[c["LCIAMethod_name"]] == CLIMATE}
    with open(GWP, newline="") as f:
        ar6 = {r["flow_id"]: float(r["value"]) for r in csv.DictReader(f) if r["impact_category_id"] == "gwp100"}
    out, missing = {}, []
    for fid, (cas, name) in OURS.items():
        r = air.get((cas, name))
        if r is None:
            cand = sorted(n for (cs, n) in air if cs == cas)
            missing.append(f"{fid}: {name!r} (CAS {cas}) not in EF 3.1 air-unspecified; same CAS: {cand[:5]}")
            continue
        u = r[h["FLOW_uuid"]]
        out[fid] = {"ef31_uuid": u, "ef31_name": r[h["FLOW_name"]], "cas": cas, "compartment": COMPARTMENT,
                    "unit": r[h["FLOW_propertyUnit"]], "ef31_climate_change": climate.get(u),
                    "ipcc_ar6_gwp100": ar6.get(fid)}
    if missing:
        raise Ef31Error("; ".join(missing))
    return {"source_id": "ef31-cfs", "file": str(path.relative_to(ROOT)), "sha256": sha256(path),
            "method": CLIMATE, "flows": out}


def load() -> dict:
    """The committed mapping (no source file needed)."""
    return json.loads(OUT.read_text()) if OUT.exists() else {"flows": {}}


def uuid_for(flow_id: str) -> str | None:
    return load()["flows"].get(flow_id, {}).get("ef31_uuid")


def main() -> int:
    d = build()
    OUT.write_text(json.dumps(d, indent=1) + "\n")
    for fid, f in d["flows"].items():
        cc, ar6 = f["ef31_climate_change"], f["ipcc_ar6_gwp100"]
        diff = "" if cc is None or ar6 is None else f"  ({cc / ar6 - 1:+.1%} vs AR6 {ar6:g})"
        print(f"{fid:<18} {f['ef31_uuid']}  {f['ef31_name']:<34} EF 3.1 climate change {cc}{diff}")
    print(f"-> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
