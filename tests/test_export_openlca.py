"""openLCA JSON-LD export (exports/openlca.py): every reference resolves inside the zip, and an LCA rebuilt from the
zip alone (default providers, impact factors) reproduces the engine's vehicle production results (A-X-03)."""
import io
import json
import zipfile

import numpy as np
import pytest

from ingestion.etl import greet

pytestmark = pytest.mark.skipif(not greet.G2.exists(), reason="GREET absent")


@pytest.fixture(scope="module")
def z():
    from exports import openlca
    return zipfile.ZipFile(io.BytesIO(openlca.export_zip()))


def _objs(z):
    return {n: json.loads(z.read(n)) for n in z.namelist() if n != "olca-schema.json"}


def _refs(o, out):
    if isinstance(o, dict):
        if "@type" in o and "@id" in o and len(o) <= 3 and "name" in o or set(o) == {"@type", "@id"}:
            out.append((o["@type"], o["@id"]))
        for v in o.values():
            _refs(v, out)
    elif isinstance(o, list):
        for v in o:
            _refs(v, out)


def test_structure_and_references(z):
    assert json.loads(z.read("olca-schema.json")) == {"version": 2}
    objs = _objs(z)
    ids = {o["@id"] for o in objs.values()}
    ids |= {u["@id"] for o in objs.values() if o["@type"] == "UnitGroup" for u in o["units"]}
    refs = []
    for o in objs.values():
        _refs({k: v for k, v in o.items() if k not in ("@id",)}, refs)
    missing = {(t, i) for t, i in refs if i not in ids}
    assert not missing, sorted(missing)[:5]
    folders = {n.split("/")[0] for n in objs}
    assert {"processes", "flows", "unit_groups", "flow_properties", "locations", "sources", "dq_systems",
            "impact_categories", "impact_methods"} <= folders
    procs = [o for o in objs.values() if o["@type"] == "Process"]
    for p in procs:
        assert sum(e["isQuantitativeReference"] for e in p["exchanges"]) == 1
    ped = [e for p in procs for e in p["exchanges"] if "dqEntry" in e]
    assert ped and all(e["dqEntry"].count(";") == 4 for e in ped)


def test_rebuilt_lca_matches_engine(z):
    from engine.from_templates import system_from_templates
    from engine.vehicle import production
    from validation import cs_a_production as csp
    objs = _objs(z)
    procs = {o["@id"]: o for o in objs.values() if o["@type"] == "Process"}
    flows = {o["@id"]: o for o in objs.values() if o["@type"] == "Flow"}
    cat = next(o for o in objs.values() if o["@type"] == "ImpactCategory")
    cf = {f["flow"]["@id"]: f["value"] for f in cat["impactFactors"]}
    pi = {pid: i for i, pid in enumerate(procs)}
    el = sorted({e["flow"]["@id"] for p in procs.values() for e in p["exchanges"]
                 if flows[e["flow"]["@id"]]["flowType"] == "ELEMENTARY_FLOW"})
    ei = {f: i for i, f in enumerate(el)}
    A, B = np.zeros((len(pi), len(pi))), np.zeros((len(ei), len(pi)))
    for pid, p in procs.items():
        j = pi[pid]
        for e in p["exchanges"]:
            sign = -1.0 if e["isInput"] else 1.0
            if e["isQuantitativeReference"]:
                A[j, j] += e["amount"]
            elif flows[e["flow"]["@id"]]["flowType"] == "ELEMENTARY_FLOW":
                B[ei[e["flow"]["@id"]], j] += sign * e["amount"]
            else:
                A[pi[e["defaultProvider"]["@id"]], j] += sign * e["amount"]
    c = np.array([cf.get(f, 0.0) for f in el])
    sysm = system_from_templates(csp.templates())
    from exports.openlca import uid
    for v in csp.vehicles():
        asm, _ = csp.assembly_process(v["vehicle"]["id"], sysm.p_index)
        want = production(sysm, v["vehicle"], v["bom"], assembly_process=asm)["total"]
        f = np.zeros(len(pi))
        f[pi[uid("process", f"vehicle-{v['vehicle']['id']}")]] = 1.0
        got = c @ B @ np.linalg.solve(A, f)
        assert got == pytest.approx(want, rel=1e-9), v["vehicle"]["id"]


def test_api_route():
    from fastapi.testclient import TestClient

    from api.main import app
    r = TestClient(app).get("/export/openlca")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert "olca-schema.json" in zipfile.ZipFile(io.BytesIO(r.content)).namelist()


def test_elementary_flows_carry_ef31_uuids():
    """Every elementary flow in the export uses its EF 3.1 reference UUID (A-X-01, ingestion/etl/ef31.py)."""
    import io
    import json as _json
    import zipfile

    from exports import openlca
    from ingestion.etl import ef31
    m = ef31.load()["flows"]
    assert m["co2-fossil-air"]["ef31_uuid"] == "08a91e70-3ddc-11dd-923d-0050c2490048"
    assert all(f["ef31_climate_change"] == f["ipcc_ar6_gwp100"] for f in m.values())     # A-EF-02: same GWP100
    z = zipfile.ZipFile(io.BytesIO(openlca.export_zip()))
    flows = [_json.loads(z.read(n)) for n in z.namelist() if n.startswith("flows/")]
    elem = [f for f in flows if f["flowType"] == "ELEMENTARY_FLOW"]
    assert elem and {f["@id"] for f in elem} <= {v["ef31_uuid"] for v in m.values()}
