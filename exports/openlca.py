"""openLCA JSON-LD export of the current release (Round 1 PDF Fig. 1 "API & exports", §1.2 "openLCA/Brightway
export" for researchers).

Format: olca-schema v2 JSON-LD zip (openLCA 2.x: File > Import > JSON-LD), one file per object in a folder per type:
    olca-schema.json, unit_groups/, flow_properties/, flows/, processes/, locations/, sources/, dq_systems/,
    impact_categories/, impact_methods/
Contents: every process of the engine catalogue (built-in templates + released contributions, so the export always
matches the API), one 'production' process per vehicle (BOM materials, cells, assembly: exactly the demand the engine
solves, engine/vehicle.py), and the IPCC AR6 GWP100 method. Each exchange keeps its pedigree as a data-quality entry
on our 5-indicator system, its log-normal GSD as uncertainty, and its source and quoted span in the description.

Ids are deterministic UUID v5 of our ids, so re-exports update the same objects in openLCA. Elementary flows carry
their EF 3.1 reference UUID (ingestion/etl/ef31.py -> data/processed/ef31_flows.json; A-X-01).

Assumptions register:
  A-X-01  Elementary flows are exported with their EF 3.1 reference UUID and name (air, unspecified; A-EF-01), so
          openLCA merges them with its EF 3.1 reference flows and the EF 3.1 LCIA methods apply directly. A flow
          missing from the mapping keeps a BharatLCA UUID (namespace below) and is listed by the export test.
  A-X-02  Unit groups and flow properties are written in the zip (mass, energy, items, ...) rather than referring to
          openLCA's reference data, so the zip imports into an empty database; in a database with reference data
          openLCA keeps both (same names).
  A-X-03  A vehicle is exported as a unit process 'production, <vehicle>' (1 item) whose inputs are the engine's
          demand vector with default providers set, so an openLCA product system built from it reproduces our
          production result (checked in tests/test_export_openlca.py).

Run:  python -m exports.openlca [out.zip]
"""
from __future__ import annotations

import io
import json
import math
import sys
import uuid
import zipfile
from pathlib import Path

from integration import conflicts, units
from integration.pedigree import DEFAULT_BASIC_UNCERTAINTY, Pedigree, gsd

NS = uuid.UUID("8f6b6d2e-5c1a-4c39-9a0e-6b1f3c2d9e41")       # BharatLCA-Auto namespace for UUID v5
SCHEMA_VERSION = 2


def _ef31() -> dict:
    from ingestion.etl import ef31
    return ef31.load()["flows"]

# (unit -> flow property, unit group, factor to the group's reference unit)
UNIT_GROUPS = {
    "mass": ("Mass", [("kg", 1.0), ("t", 1000.0), ("g", 0.001)]),
    "energy": ("Energy", [("MJ", 1.0), ("kWh", 3.6)]),
    "items": ("Number of items", [("item", 1.0)]),
    "transport": ("Goods transport (mass*distance)", [("t*km", 1.0)]),
    "length": ("Length", [("km", 1.0)]),
    "volume": ("Volume", [("m^3", 1.0), ("L", 0.001)]),
    "area": ("Area", [("m^2", 1.0)]),
}
UNIT_TO_GROUP = {u: g for g, (_, us) in UNIT_GROUPS.items() for u, _ in us}
PEDIGREE = ("reliability", "completeness", "temporal", "geographic", "technological")


def uid(kind: str, key: str) -> str:
    return str(uuid.uuid5(NS, f"{kind}:{key}"))


def ref(typ: str, id_: str, name: str | None = None) -> dict:
    out = {"@type": typ, "@id": id_}
    if name:
        out["name"] = name
    return out


class Export:
    def __init__(self) -> None:
        self.objs: dict[tuple[str, str], dict] = {}

    def put(self, folder: str, obj: dict) -> dict:
        self.objs[(folder, obj["@id"])] = obj
        return obj

    # ------------------------------------------------------------------ reference data
    def units(self) -> None:
        for g, (prop, us) in UNIT_GROUPS.items():
            gid, pid = uid("unit_group", g), uid("flow_property", g)
            self.put("unit_groups", {
                "@type": "UnitGroup", "@id": gid, "name": f"Units of {prop.lower()}", "version": "1.0",
                "defaultFlowProperty": ref("FlowProperty", pid, prop),
                "units": [{"@type": "Unit", "@id": uid("unit", u), "name": u, "conversionFactor": f,
                           "isRefUnit": i == 0} for i, (u, f) in enumerate(us)]})
            self.put("flow_properties", {"@type": "FlowProperty", "@id": pid, "name": prop, "version": "1.0",
                                         "flowPropertyType": "PHYSICAL_QUANTITY",
                                         "unitGroup": ref("UnitGroup", gid, f"Units of {prop.lower()}")})

    def dq_system(self) -> dict:
        did = uid("dq_system", "pedigree")
        labels = {1: "1 (best)", 2: "2", 3: "3", 4: "4", 5: "5 (worst)"}
        self.put("dq_systems", {
            "@type": "DQSystem", "@id": did, "name": "BharatLCA-Auto pedigree matrix (Weidema & Wesnaes 1996)",
            "version": "1.0", "hasUncertainties": True,
            "description": "Five indicators, scores 1 best to 5 worst; converted to a log-normal GSD in "
                           "integration/pedigree.py (Round 1 PDF §4.4).",
            "indicators": [{"@type": "DQIndicator", "name": k, "position": i + 1,
                            "scores": [{"@type": "DQScore", "position": s, "label": labels[s], "uncertainty": 0.0}
                                       for s in range(1, 6)]} for i, k in enumerate(PEDIGREE)]})
        return ref("DQSystem", did, "BharatLCA-Auto pedigree matrix (Weidema & Wesnaes 1996)")

    def location(self, code: str) -> dict:
        from integration.geo import STATES
        names = {"IN": "India", "RoW": "Rest of the world", "GLO": "Global"} | STATES
        lid = uid("location", code)
        self.put("locations", {"@type": "Location", "@id": lid, "name": names.get(code, code), "code": code,
                               "version": "1.0"})
        return ref("Location", lid, names.get(code, code))

    def source(self, sid: str, meta: dict) -> dict:
        s = meta.get(sid, {})
        oid = uid("source", sid)
        self.put("sources", {"@type": "Source", "@id": oid, "name": s.get("title", sid), "version": "1.0",
                             "url": s.get("url") or None, "textReference": f"{s.get('publisher', '')} [{sid}]",
                             "description": f"BharatLCA source id {sid}; tier {s.get('tier', '?')}; "
                                            f"licence {s.get('licence', '?')}"})
        return ref("Source", oid, s.get("title", sid))

    # ------------------------------------------------------------------ flows and processes
    def flow(self, f: dict) -> dict:
        g = UNIT_TO_GROUP.get(f["unit"])
        if g is None:
            raise ValueError(f"flow {f['id']}: unit {f['unit']!r} has no unit group")
        prop = UNIT_GROUPS[g][0]
        elementary = f["kind"] == "elementary"
        ef = _ef31().get(f["id"]) if elementary else None
        fid = f.get("ef31_uuid") or (ef or {}).get("ef31_uuid") or uid("flow", f["id"])
        self.put("flows", {
            "@type": "Flow", "@id": fid, "name": f["name"], "version": "1.0",
            "flowType": "ELEMENTARY_FLOW" if elementary else "PRODUCT_FLOW",
            "category": ("Elementary flows/" + f.get("category", "unspecified")) if elementary else "BharatLCA-Auto",
            "description": f"BharatLCA flow id {f['id']}" + (f"; EF 3.1 reference flow '{ef['ef31_name']}', "
                                                             f"CAS {ef['cas']}" if ef else ""),
            **({"cas": ef["cas"]} if ef else {}),
            "flowProperties": [{"@type": "FlowPropertyFactor", "conversionFactor": 1.0, "isRefFlowProperty": True,
                                "flowProperty": ref("FlowProperty", uid("flow_property", g), prop)}]})
        return {"ref": ref("Flow", fid, f["name"]), "unit": f["unit"], "group": g}

    def exchange(self, n: int, fl: dict, amount: float, is_input: bool, unit: str, *, provider: str | None = None,
                 ped: dict | None = None, ub: float = DEFAULT_BASIC_UNCERTAINTY, desc: str | None = None,
                 qref: bool = False) -> dict:
        g = fl["group"]
        ex = {"@type": "Exchange", "internalId": n, "isInput": is_input, "amount": amount, "flow": fl["ref"],
              "unit": ref("Unit", uid("unit", unit), unit),
              "flowProperty": ref("FlowProperty", uid("flow_property", g), UNIT_GROUPS[g][0]),
              "isQuantitativeReference": qref}
        if provider:
            ex["defaultProvider"] = ref("Process", uid("process", provider))
        if ped:
            p = Pedigree(**ped)
            ex["dqEntry"] = "(" + ";".join(str(ped[k]) for k in PEDIGREE) + ")"
            sd = gsd(p, ub)
            if sd > 1.0 and amount > 0:
                ex["uncertainty"] = {"@type": "Uncertainty", "distributionType": "LOGARITHMIC_NORMAL_DISTRIBUTION",
                                     "geomMean": amount, "geomSd": sd}
        if desc:
            ex["description"] = desc
        return ex


def build(payloads: list[dict] | None = None, vehicles: list[dict] | None = None) -> dict[tuple[str, str], dict]:
    """All JSON-LD objects {(folder, @id): object} of the current catalogue."""
    import csv

    from engine.from_templates import CF_SEED, system_from_templates
    from engine.vehicle import demand_by_component, producers
    from validation import cs_a_production as csp
    payloads = csp.templates() if payloads is None else payloads
    vehicles = csp.vehicles() if vehicles is None else vehicles
    meta: dict[str, dict] = {}
    with (Path(__file__).resolve().parents[1] / "data" / "sources.csv").open() as fh:
        for r in csv.DictReader(fh):
            meta[r["id"]] = r
    for t in payloads:
        for s in t.get("sources", []):
            meta.setdefault(s["id"], s)

    x = Export()
    x.units()
    dq = x.dq_system()
    flows: dict[str, dict] = {}
    for t in payloads:
        for f in t["flows"]:
            if f["id"] not in flows:
                flows[f["id"]] = x.flow(f)
    procs: dict[str, dict] = {}
    for t in payloads:
        for p in t["processes"]:
            procs[p["id"]] = p
    for pid, p in procs.items():
        rf = flows[p["reference_flow_id"]]
        exs = [x.exchange(1, rf, units.convert(p["reference_amount"], p["reference_unit"], rf["unit"]), False,
                          rf["unit"], qref=True)]
        srcs = {}
        for i, e in enumerate(p["exchanges"], start=2):
            e = conflicts.resolve(e)   # selected value; the spread is folded into U_b (A-INT-02)
            fl = flows[e["flow_id"]]
            prov = e.get("provenance", {})
            if prov.get("source_id"):
                srcs[prov["source_id"]] = x.source(prov["source_id"], meta)
            desc = "; ".join(f"{k}: {prov[k]}" for k in ("source_id", "page", "table_ref", "quoted_span") if prov.get(k))
            if e.get("candidates"):
                desc += "; other sources: " + ", ".join(f"{c['provenance']['source_id']} {c['amount']} {c['unit']}"
                                                         for c in e["candidates"] if not c["selected"])
            ub = e.get("basic_uncertainty", DEFAULT_BASIC_UNCERTAINTY)
            ub = math.exp(math.hypot(math.log(ub), 2 * e["spread_sigma"]))   # sigma = 0.5*sqrt(ln(U_b)^2 + ...)
            exs.append(x.exchange(i, fl, units.convert(e["amount"], e["unit"], fl["unit"]), e["direction"] == "input",
                                  fl["unit"], provider=e.get("provider_process_id"), ped=e.get("pedigree"),
                                  ub=ub, desc=desc or None))
        x.put("processes", {
            "@type": "Process", "@id": uid("process", pid), "name": p["name"], "version": "1.0",
            "processType": "UNIT_PROCESS", "category": f"BharatLCA-Auto/{p.get('tech_route') or 'processes'}",
            "description": f"BharatLCA process id {pid}; reference year {p['year']}; gap-filling level "
                           f"{p.get('gapfill_level', 1)}" + ("; SYNTHETIC" if p.get("is_synthetic") else ""),
            "location": x.location(p["state_code"]), "exchangeDqSystem": dq, "exchanges": exs,
            "processDocumentation": {"@type": "ProcessDocumentation", "validFrom": f"{p['year']}-01-01",
                                     "validUntil": f"{p['year']}-12-31", "sources": list(srcs.values())}})
    # vehicles (A-X-03)
    sysm = system_from_templates(payloads)
    prod = producers(sysm)
    proc_flow = {pid: p["reference_flow_id"] for pid, p in procs.items()}
    for v in vehicles:
        veh, bom = v["vehicle"], v["bom"]
        asm, _ = csp.assembly_process(veh["id"], sysm.p_index)
        demand: dict[str, float] = {}
        for d in demand_by_component(veh, bom, prod, asm).values():
            for p, a in d.items():
                demand[p] = demand.get(p, 0.0) + a
        vf = x.flow({"id": f"vehicle-{veh['id']}", "name": f"vehicle, {veh['name']}", "kind": "technosphere",
                     "unit": "item"})
        exs = [x.exchange(1, vf, 1.0, False, "item", qref=True)]
        for i, (p, a) in enumerate(sorted(demand.items()), start=2):
            fl = flows[proc_flow[p]]
            exs.append(x.exchange(i, fl, a, True, fl["unit"], provider=p))
        x.put("processes", {
            "@type": "Process", "@id": uid("process", f"vehicle-{veh['id']}"), "name": f"production, {veh['name']}",
            "version": "1.0", "processType": "UNIT_PROCESS", "category": "BharatLCA-Auto/vehicles",
            "description": f"Cradle-to-gate production of {veh['name']} ({veh['powertrain']}, kerb {veh['kerb_mass_kg']} "
                           f"kg): BOM materials, traction cells and assembly as solved by the BharatLCA engine "
                           "(engine/vehicle.py). Use phase and end of life are scenario-dependent and computed by the API.",
            "location": x.location("IN"), "exchanges": exs})
    # IPCC AR6 GWP100
    cid, mid = uid("impact_category", "gwp100"), uid("impact_method", "ipcc-ar6-gwp100")
    factors = []
    with CF_SEED.open() as fh:
        for r in csv.DictReader(fh):
            if r["flow_id"] in flows:
                fl = flows[r["flow_id"]]
                factors.append({"@type": "ImpactFactor", "value": float(r["value"]), "flow": fl["ref"],
                                "unit": ref("Unit", uid("unit", fl["unit"]), fl["unit"]),
                                "flowProperty": ref("FlowProperty", uid("flow_property", fl["group"]),
                                                    UNIT_GROUPS[fl["group"]][0])})
    x.put("impact_categories", {"@type": "ImpactCategory", "@id": cid, "name": "Climate change, GWP100 (IPCC AR6)",
                                "version": "1.0", "refUnit": "kg CO2e", "impactFactors": factors})
    x.put("impact_methods", {"@type": "ImpactMethod", "@id": mid, "name": "IPCC AR6 GWP100 (BharatLCA-Auto)",
                             "version": "1.0", "impactCategories": [ref("ImpactCategory", cid,
                                                                        "Climate change, GWP100 (IPCC AR6)")]})
    return x.objs


def to_zip(objs: dict[tuple[str, str], dict]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("olca-schema.json", json.dumps({"version": SCHEMA_VERSION}))
        for (folder, oid), obj in sorted(objs.items()):
            z.writestr(f"{folder}/{oid}.json", json.dumps(obj, indent=1, ensure_ascii=False))
    return buf.getvalue()


def export_zip() -> bytes:
    return to_zip(build())


def main(argv: list[str]) -> int:
    out = Path(argv[0]) if argv else Path("bharatlca-auto-openlca.zip")
    objs = build()
    out.write_bytes(to_zip(objs))
    count: dict[str, int] = {}
    for folder, _ in objs:
        count[folder] = count.get(folder, 0) + 1
    print(f"wrote {out}: " + ", ".join(f"{n} {k}" for k, n in sorted(count.items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
