"""N9 (stretch): product carbon footprint (PCF) summary export, and supplier footprint summaries (PDF §1.2: OEMs and
suppliers need "supplier footprint summaries"; §4.1: "cradle-to-gate for supplier footprints").

A PCF summary covers one vehicle at the factory gate, or one of its components (materials and their production, no
assembly). Its fields are modelled on the WBCSD PACT Pathfinder data model (the PDF's P1 phase names PACT/Catena-X
formats for supplier data), so a supplier or OEM can map it into their exchange format. It is a summary from an open
reference database, not a verified PCF and not a certified PACT conformance (PDF §8: results are not certification).

Every number comes from the engine (the same LCI as the dashboard); the provenance of every input is on the
Provenance page under the process ids listed in `contributors`.

Assumptions register:
  A-X-04  Supplier footprints are cradle-to-gate per component: the BOM lines of that component (materials, with the
          material-processing steps in each catalogue process) and, for the traction battery, its cells. Vehicle
          assembly is reported only at vehicle level. The cell origin and recycled content follow the scenario
          defaults (imported cells; BWMR battery minimum for the reference year).
  A-X-05  primaryDataShare is 0: no value comes from the reporting company's own supply chain. The share of the
          footprint resting on Indian data (gap-filling levels 1-3) is given instead as `indianDataShare`, and the
          exempted share is the cut-off rule's estimate (validation/cutoff.py).
"""
from __future__ import annotations

import datetime as dt
import uuid

from engine import recycled
from engine.vehicle import demand_by_component, producers

NS = uuid.UUID("8f6b6d2e-5c1a-4c39-9a0e-6b1f3c2d9e41")      # as exports/openlca.py
BATTERY = ("battery-pack", "cells")
TOP = 5


def _parts(vehicle_id: str):
    from api import service
    from validation import cs_a_production as csp
    system = service._model()[0]
    v = service._vehicle(vehicle_id)
    asm, _ = csp.assembly_process(vehicle_id, system.p_index)
    parts = demand_by_component(v["vehicle"], v["bom"], producers(system), asm)
    if parts.get("cells"):                                    # one traction battery = pack + cells
        bat = parts.setdefault("battery-pack", {})
        for p, a in parts.pop("cells").items():
            bat[p] = bat.get(p, 0.0) + a
    return system, v, parts


def _summary(system, demand: dict[str, float], extra: float = 0.0) -> dict:
    from api import service
    r = system.solve(demand)
    k = system.categories.index("gwp100")
    contrib = {p.id: float(r.contributions[k, j]) for j, p in enumerate(system.processes) if r.contributions[k, j]}
    meta = service._model()[1]
    total = float(r.scores[k]) + extra
    cf = system.cfs["gwp100"]
    flow = lambda f: float(r.inventory[system.e_index[f]] * cf.get(f, 0.0)) if f in system.e_index else 0.0
    luc, bio = flow("co2-luc-air"), flow("ch4-biogenic-air")
    ind = sum(x for p, x in contrib.items() if meta.get(p, {}).get("gapfill", 4) <= 3)
    top = sorted(contrib.items(), key=lambda kv: -abs(kv[1]))[:TOP]
    return {"kg": total, "fossil": total - luc - bio, "biogenic": bio, "luc": luc,
            "indian_share": ind / sum(contrib.values()) if contrib else 0.0,
            "dq": service._dq(contrib),
            "contributors": [{"process_id": p, "kg_co2e": x, "share": x / total} for p, x in top]}


def components(vehicle_id: str, reference_year: int = 2026) -> list[dict]:
    """Supplier footprint summaries: cradle-to-gate kg CO2e per component of one vehicle."""
    system, v, parts = _parts(vehicle_id)
    mass: dict[str, float] = {}
    for ln in v["bom"]:
        mass[ln["component"]] = mass.get(ln["component"], 0.0) + ln["mass_kg"]
    rc = recycled.battery_delta(system, v["bom"], recycled.battery_share({"purchase_year": reference_year}))
    out = []
    for comp, d in parts.items():
        if comp == "assembly":
            continue
        s = _summary(system, d, rc if comp == "battery-pack" else 0.0)
        out.append({"component": comp, "mass_kg": mass.get(comp, 0.0), "kg_co2e": s["kg"],
                    "kg_co2e_per_kg": s["kg"] / mass[comp] if mass.get(comp) else None,
                    "indian_data_share": s["indian_share"], "dq": s["dq"], "contributors": s["contributors"]})
    return sorted(out, key=lambda x: -x["kg_co2e"])


def pcf(vehicle_id: str, component: str | None = None, reference_year: int = 2026) -> dict:
    """PACT-style PCF summary of a vehicle (cradle to factory gate) or one component (cradle to gate)."""
    from api import service
    from validation import cutoff
    system, v, parts = _parts(vehicle_id)
    veh = v["vehicle"]
    if component is not None and (component == "assembly" or component not in parts):
        raise service.NotFound(f"no component {component!r} in {vehicle_id!r}")
    demand: dict[str, float] = {}
    for c, d in parts.items():
        if component is None or c == component:
            for p, a in d.items():
                demand[p] = demand.get(p, 0.0) + a
    rc = (recycled.battery_delta(system, v["bom"], recycled.battery_share({"purchase_year": reference_year}))
          if component in (None, "battery-pack") else 0.0)
    s = _summary(system, demand, rc)
    lines = [ln for ln in v["bom"] if component is None or ln["component"] == component]
    mass = sum(ln["mass_kg"] for ln in lines)
    cut = next(r for r in cutoff.check() if r["vehicle"] == vehicle_id)
    exempt = (sum(x["gwp_share"] for x in cut["lines"]) if component is None
              else sum(x["gwp_share"] for x in cut["lines"] if x["component"] == component))
    from api.main import release as current_release
    rel = current_release()
    name = veh["name"] if component is None else f"{component} of {veh['name']}"
    key = f"{vehicle_id}/{component or 'vehicle'}/{reference_year}/{rel.get('data_hash') or 'unreleased'}"
    return {
        "id": str(uuid.uuid5(NS, "pcf:" + key)),
        "specVersion": "PACT-style summary (fields modelled on the PACT Pathfinder data model; not a verified PCF)",
        "version": 1,
        "created": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "status": "Active",
        "companyName": "BharatLCA-Auto open reference data (Team D4C)",
        "productDescription": name,
        "productIds": [f"urn:bharatlca:vehicle:{vehicle_id}" + (f":component:{component}" if component else "")],
        "comment": ("Cradle to factory gate (materials, components, battery, assembly)" if component is None else
                    "Cradle to gate of this component's materials and their processing (no vehicle assembly)"),
        "pcf": {
            "declaredUnit": "kilogram",
            "unitaryProductAmount": mass,
            "pCfExcludingBiogenic": (s["kg"] - s["biogenic"]) / mass,
            "pCfIncludingBiogenic": s["kg"] / mass,
            "fossilGhgEmissions": s["fossil"] / mass,
            "otherBiogenicGhgEmissions": s["biogenic"] / mass,
            "dLucGhgEmissions": s["luc"] / mass,
            "characterizationFactors": "AR6",
            "ipccCharacterizationFactorsSources": ["AR6"],
            "crossSectoralStandardsUsed": ["ISO Standard 14067", "ISO Standard 14044"],
            "boundaryProcessesDescription": "See productDescription and comment; process list in contributors.",
            "referencePeriodStart": f"{reference_year}-01-01T00:00:00Z",
            "referencePeriodEnd": f"{reference_year}-12-31T23:59:59Z",
            "geographyCountry": "IN",
            "exemptedEmissionsPercent": 100 * exempt,
            "exemptedEmissionsDescription": "Unspecified BOM remainder ('other'), PDF §4.1 cut-off rule",
            "packagingEmissionsIncluded": False,
            "primaryDataShare": 0.0,
        },
        "extensions": {
            "totalKgCo2e": s["kg"],
            "indianDataShare": s["indian_share"],
            "dataQuality": s["dq"],
            "contributors": s["contributors"],
            "release": rel,
            "assumptions": ["A-X-04", "A-X-05"],
        },
    }
