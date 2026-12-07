"""Load a filled process template into PostgreSQL (ingestion path 1 of 3, PDF §3).

Pipeline: validate (schema + semantics) -> normalise units, state codes -> pedigree -> GSD
-> insert source, flow, provenance, process, exchange -> audit log. All in one transaction.

    python -m ingestion.templates_loader path/to/template.json --submitter "name"
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from db.connect import connect
from integration import conflicts, geo, units
from integration.pedigree import DEFAULT_BASIC_UNCERTAINTY, Pedigree
from integration.validate import check_bom_payload, check_process_payload


class LoadError(RuntimeError):
    def __init__(self, checks: list[dict]):
        self.checks = checks
        failed = [c for c in checks if not c["passed"]]
        super().__init__("; ".join(c["message"] for c in failed) or "checks failed")


def _doc_sha(prov: dict) -> str | None:
    """Document hash of a provenance record: given in the template, else the source's primary document."""
    if prov.get("doc_sha256"):
        return prov["doc_sha256"]
    from scripts.build_documents import primary
    return primary().get(prov["source_id"])


def _known(cur) -> tuple[dict[str, str], set[str], set[str]]:
    cur.execute("SELECT id, unit FROM flow")
    flows = dict(cur.fetchall())
    cur.execute("SELECT id FROM source")
    sources = {r[0] for r in cur.fetchall()}
    cur.execute("SELECT id FROM process")
    procs = {r[0] for r in cur.fetchall()}
    return flows, sources, procs


def load_process_template(conn: psycopg.Connection, payload: dict, extractor: str = "template") -> dict:
    """Validate and insert. Returns {'checks': [...], 'processes': [...], 'exchanges': n}."""
    with conn.transaction():
        cur = conn.cursor()
        flows, sources, procs = _known(cur)
        checks = check_process_payload(payload, flows, sources, procs)
        if not all(c["passed"] for c in checks):
            raise LoadError(checks)

        for s in payload["sources"]:
            cur.execute(
                """INSERT INTO source (id, title, publisher, url, year, tier, licence, sha256, notes)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING""",
                (s["id"], s["title"], s["publisher"], s.get("url"), s.get("year"), s["tier"],
                 s["licence"], s.get("sha256") or _doc_sha({"source_id": s["id"]}), s.get("notes")),
            )
        for f in payload["flows"]:
            cur.execute(
                """INSERT INTO flow (id, name, kind, unit, category, ef31_uuid)
                   VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING""",
                (f["id"], f["name"], f["kind"], f["unit"], f.get("category"), f.get("ef31_uuid")),
            )
            flows[f["id"]] = f["unit"]

        # Insert all processes first so provider references inside one submission resolve.
        for p in payload["processes"]:
            ref_amount = units.convert(p["reference_amount"], p["reference_unit"], flows[p["reference_flow_id"]])
            cur.execute(
                """INSERT INTO process (id, name, reference_flow, reference_amount, state_code, year,
                                        tech_route, is_synthetic, gapfill_level)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (p["id"], p["name"], p["reference_flow_id"], ref_amount, geo.normalise(p["state_code"]),
                 p["year"], p.get("tech_route"), p.get("is_synthetic", False), p.get("gapfill_level", 1)),
            )

        n_ex = 0
        for p in payload["processes"]:
            for ex in p["exchanges"]:
                ex = conflicts.resolve(ex)   # conflicting sources kept side by side (PDF §5)

                def new_prov(prov: dict) -> int:
                    cur.execute(
                        """INSERT INTO provenance (source_id, doc_sha256, page, table_ref, quoted_span, extractor,
                                                  extractor_version)
                           VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                        (prov["source_id"], _doc_sha(prov), prov.get("page"), prov.get("table_ref"),
                         prov.get("quoted_span"), prov.get("extractor", extractor),
                         f"template-{payload['template_version']}"),
                    )
                    return cur.fetchone()[0]
                prov_id = new_prov(ex["provenance"])
                ped = Pedigree(**ex["pedigree"])
                ub = ex.get("basic_uncertainty", DEFAULT_BASIC_UNCERTAINTY)
                cur.execute(
                    """INSERT INTO exchange (process_id, flow_id, direction, amount, provider_process_id,
                           provenance_id, dqi_reliability, dqi_completeness, dqi_temporal, dqi_geographic,
                           dqi_technological, basic_uncertainty, gsd, parameter)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (p["id"], ex["flow_id"], ex["direction"],
                     units.convert(ex["amount"], ex["unit"], flows[ex["flow_id"]]),
                     ex.get("provider_process_id"), prov_id,
                     ped.reliability, ped.completeness, ped.temporal, ped.geographic, ped.technological,
                     ub, math.exp(conflicts.exchange_sigma(ex)), ex.get("parameter")),
                )
                n_ex += 1
                if ex.get("candidates"):
                    cur.execute("SELECT currval(pg_get_serial_sequence('exchange', 'id'))")
                    ex_id = cur.fetchone()[0]
                    for c in ex["candidates"]:
                        pid = prov_id if c["selected"] else new_prov(c["provenance"])
                        cur.execute("""INSERT INTO exchange_candidate (exchange_id, provenance_id, amount, dqi_mean, selected)
                                       VALUES (%s,%s,%s,%s,%s)""",
                                    (ex_id, pid, units.convert(c["amount"], c["unit"], flows[ex["flow_id"]]),
                                     c["dqi_mean"], c["selected"]))

        cur.execute(
            """INSERT INTO audit_log (actor, action, object_type, object_id, after)
               VALUES (%s, 'load_template', 'submission', %s, %s)""",
            (payload["submitter"], ",".join(p["id"] for p in payload["processes"]),
             Jsonb({"processes": len(payload["processes"]), "exchanges": n_ex})),
        )
    return {"checks": checks, "processes": [p["id"] for p in payload["processes"]], "exchanges": n_ex}


def load_bom_template(conn: psycopg.Connection, payload: dict, extractor: str = "template") -> dict:
    """Validate and insert a vehicle + BOM (contracts/templates/bom.schema.json). Replaces an existing vehicle."""
    def prov_id(cur, prov: dict) -> int:
        cur.execute(
            """INSERT INTO provenance (source_id, doc_sha256, page, table_ref, quoted_span, extractor, extractor_version)
               VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
            (prov["source_id"], _doc_sha(prov), prov.get("page"), prov.get("table_ref"), prov.get("quoted_span"),
             extractor, f"template-{payload['template_version']}"))
        return cur.fetchone()[0]

    with conn.transaction():
        cur = conn.cursor()
        flows, sources, _ = _known(cur)
        checks = check_bom_payload(payload, flows, sources)
        if not all(c["passed"] for c in checks):
            raise LoadError(checks)
        v = payload["vehicle"]
        cur.execute("DELETE FROM vehicle WHERE id = %s", (v["id"],))
        cur.execute(
            """INSERT INTO vehicle (id, name, segment, powertrain, kerb_mass_kg, lab_energy, lab_energy_unit,
                                    lab_cycle, battery_kwh, is_synthetic, provenance_id)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (v["id"], v["name"], v["segment"], v["powertrain"], v["kerb_mass_kg"], v["lab_energy"],
             v["lab_energy_unit"], v.get("lab_cycle", "MIDC"), v.get("battery_kwh"), v.get("is_synthetic", False),
             prov_id(cur, v["provenance"])))
        bom_id = f"{v['id']}-bom"
        cur.execute("INSERT INTO bom (id, vehicle_id) VALUES (%s, %s)", (bom_id, v["id"]))
        for b in payload["bom"]:
            cur.execute(
                """INSERT INTO bom_item (bom_id, component, material_flow_id, mass_kg, origin, battery_id, provenance_id)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                (bom_id, b["component"], b["material_flow_id"], b["mass_kg"], b["origin"], b.get("battery_id"),
                 prov_id(cur, b["provenance"])))
        cur.execute(
            """INSERT INTO audit_log (actor, action, object_type, object_id, after)
               VALUES (%s, 'load_template', 'bom', %s, %s)""",
            (payload["submitter"], v["id"], Jsonb({"lines": len(payload["bom"])})))
    return {"checks": checks, "vehicle": v["id"], "bom_id": bom_id, "lines": len(payload["bom"])}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("template", type=Path)
    args = ap.parse_args(argv)
    payload = json.loads(args.template.read_text())
    with connect() as conn:
        try:
            out = load_process_template(conn, payload)
        except LoadError as e:
            for c in e.checks:
                if not c["passed"]:
                    print(f"FAIL [{c['check']}] {c['message']}", file=sys.stderr)
            return 1
    print(f"loaded {len(out['processes'])} processes, {out['exchanges']} exchanges")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
