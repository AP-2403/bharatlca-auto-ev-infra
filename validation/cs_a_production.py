"""CS-A vehicle production (cradle-to-gate) for the four compact cars, compared with the Indian literature ranges in
the ICCT review (Anup & Suman 2025, source icct-india-lca-2025):
  Table 20  vehicle production excl. battery, kg CO2e per kg vehicle (sedan): ICE 2.8-4.7, HEV 4.3, BEV 3.3
  Table 18  battery production, kg CO2e per kWh: 68-297 (NMC 68-164, LFP 297 in one study)
The comparison is a plausibility check (PDF §4.5), not a calibration: nothing is tuned to these numbers.

Assembly per vehicle follows the gap-filling order: the OEM's own BRSR (level 1) -> Indian OEM average (level 2;
OEMs without BRSR or not loaded yet) -> GREET unit process re-run with Indian electricity (level 4).

Run:  python -m validation.cs_a_production
"""
from __future__ import annotations

import json

from engine.from_templates import system_from_templates
from engine.vehicle import production
from ingestion.etl import catalogue

TEMPLATES = catalogue.TEMPLATES
ICCT_VEHICLE_KG_PER_KG = {"ICE": (2.8, 4.7), "HEV": (4.3, 4.3), "BEV": (3.3, 3.3)}     # Table 20, sedan
ICCT_BATTERY_KG_PER_KWH = (68.0, 297.0)                                                # Table 18
PT_CLASS = {"petrol-E20": "ICE", "diesel": "ICE", "CNG": "ICE", "strong-hybrid": "HEV", "BEV": "BEV"}
OEM = {"compact-dzire-petrol": "msil", "compact-dzire-cng": "msil", "compact-tigor-bev": "tml",
       "compact-city-ehev": "hcil"}                 # hcil: Honda Cars India, unlisted -> no BRSR
GREET_ASSEMBLY = "vehicle-assembly-greet-in-2023"


def assembly_process(vehicle_id: str, process_ids) -> tuple[str, int]:
    """(process id, gap-filling level) for the vehicle's assembly, by the gap-filling order."""
    ids = set(process_ids)
    oem = OEM.get(vehicle_id)                       # a contributed vehicle has no maker's own (BRSR) assembly
    own = sorted(p for p in ids if oem and p.startswith(f"vehicle-assembly-{oem}-in-"))
    if own:
        return own[-1], 1
    avg = sorted(p for p in ids if p.startswith("vehicle-assembly-in-avg-"))
    if avg:
        return avg[-1], 2
    return GREET_ASSEMBLY, 4


def templates() -> list[dict]:
    names = ("steel_routes_mos2024.json", "aluminium_in_2023.json", "greet_materials_in_2023.json",
             "material_catalogue_in_2023.json", "manufacturing_in_2023.json", "brsr_assembly_in.json")
    from ingestion.contribute import released_payloads
    return [json.loads((TEMPLATES / n).read_text()) for n in names if (TEMPLATES / n).exists()] \
        + released_payloads("process")                   # PDF §5 step 5: released contributions


def vehicles() -> list[dict]:
    from ingestion.contribute import released_payloads
    return [json.loads(p.read_text()) for p in sorted((TEMPLATES / "vehicles").glob("*.json"))] \
        + released_payloads("bom")


def run() -> list[dict]:
    sysm = system_from_templates(templates())
    out = []
    for v in vehicles():
        veh = v["vehicle"]
        asm, level = assembly_process(veh["id"], sysm.p_index)
        r = production(sysm, veh, v["bom"], assembly_process=asm)
        bc = r["by_component"]
        battery = bc.get("battery-pack", 0.0) + bc.get("cells", 0.0)
        out.append({"id": veh["id"], "powertrain": veh["powertrain"], "kerb_kg": veh["kerb_mass_kg"],
                    "assembly_process": asm, "assembly_level": level,
                    "total": r["total"], "by_component": bc, "battery": battery,
                    "battery_per_kwh": battery / veh["battery_kwh"] if veh.get("battery_kwh") else None,
                    "glider_per_kg": (r["total"] - battery) / veh["kerb_mass_kg"]})
    return out


def main() -> int:
    for r in run():
        cls = PT_CLASS[r["powertrain"]]
        lo, hi = ICCT_VEHICLE_KG_PER_KG[cls]
        comps = ", ".join(f"{k} {v:.0f}" for k, v in sorted(r["by_component"].items(), key=lambda kv: -kv[1]))
        print(f"{r['id']:22s} production {r['total']:6.0f} kg CO2e = {r['total'] / r['kerb_kg']:.2f} /kg kerb")
        print(f"{'':22s}   {comps}")
        print(f"{'':22s}   assembly: {r['assembly_process']} (gap-filling level {r['assembly_level']})")
        print(f"{'':22s}   excl. battery {r['glider_per_kg']:.2f} kg CO2e/kg  (ICCT {cls} sedan {lo}-{hi})"
              + (f"; battery {r['battery']:.0f} kg = {r['battery_per_kwh']:.0f} kg CO2e/kWh "
                 f"(ICCT {ICCT_BATTERY_KG_PER_KWH[0]:.0f}-{ICCT_BATTERY_KG_PER_KWH[1]:.0f})"
                 if r["battery_per_kwh"] else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
