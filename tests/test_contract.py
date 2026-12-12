"""The API serves exactly what contracts/api/openapi.yaml lists, and nothing else: the same operations (method and
path), the same parameters with the same names, places and choices, and the same version. The web app's types
(web/src/api/schema.d.ts) are generated from that file, so a drift here would be a drift in the dashboard."""
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")
pytest.importorskip("fastapi")

CONTRACT = Path(__file__).resolve().parents[1] / "contracts" / "api" / "openapi.yaml"
DOCS_PAGES = {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}


@pytest.fixture(scope="module")
def both():
    from api import main
    return yaml.safe_load(CONTRACT.read_text()), main.app.openapi()


def _ops(spec: dict) -> set[tuple[str, str]]:
    return {(m.upper(), p) for p, ops in spec["paths"].items() for m in ops if m in
            ("get", "post", "put", "patch", "delete")}


def _params(spec: dict, op: dict) -> dict[tuple[str, str], dict]:
    out = {}
    for p in op.get("parameters") or []:
        if "$ref" in p:
            p = spec["components"]["parameters"][p["$ref"].rsplit("/", 1)[1]]
        out[(p["in"], p["name"])] = p
    return out


def _enum(schema: dict) -> list | None:
    for s in [schema, *(schema.get("anyOf") or [])]:
        if "enum" in s:
            return sorted(s["enum"])
    return None


def test_the_same_operations_in_code_and_contract(both):
    spec, live = both
    assert _ops(live) == _ops(spec), {"only in the code": sorted(_ops(live) - _ops(spec)),
                                      "only in the contract": sorted(_ops(spec) - _ops(live))}
    assert len(_ops(spec)) >= 97


def test_the_same_parameters_and_choices(both):
    spec, live = both
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            want, got = _params(spec, op), _params(live, live["paths"][path][method])
            assert set(want) == set(got), (method, path, set(want) ^ set(got))
            for key, p in want.items():
                assert bool(p.get("required")) == bool(got[key].get("required")), (method, path, key)
                code_enum = _enum(got[key].get("schema") or {})
                if code_enum is not None:        # a choice the code enforces is the choice the contract offers
                    assert code_enum == _enum(p.get("schema") or {}), (method, path, key)


def test_every_route_of_the_app_is_in_the_contract():
    """Also the routes FastAPI would leave out of its own schema (include_in_schema=False)."""
    from fastapi.routing import APIRoute

    from api import main
    spec = yaml.safe_load(CONTRACT.read_text())
    try:
        from fastapi.routing import iter_route_contexts
        routes = list(iter_route_contexts(main.app.routes))
    except ImportError:
        routes = main.app.routes
    declared = _ops(spec)
    for route in routes:
        original = getattr(route, "original_route", route)
        if not isinstance(original, APIRoute):
            assert route.path in DOCS_PAGES, route.path
            continue
        path = route.path.replace(":path}", "}")              # {pk:path}: a converter, the same template
        for m in route.methods - {"HEAD", "OPTIONS"}:
            assert (m, path) in declared, (m, route.path)


def test_one_version_and_no_frozen_label(both):
    spec, live = both
    assert live["info"]["version"] == spec["info"]["version"] != "1.0.0"
    assert "FROZEN" not in spec["info"]["description"]
    assert spec["info"]["version"] in spec["info"]["description"]          # the change list names it


def test_every_error_answer_uses_the_envelope(both):
    """Each 4xx/5xx of the contract is the Error schema (or the console's error, which extends it)."""
    spec, _ = both
    shared = spec["components"]["responses"]
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            for code, resp in (op.get("responses") or {}).items():
                if not str(code).startswith(("4", "5")):
                    continue
                if "$ref" in resp:
                    resp = shared[resp["$ref"].rsplit("/", 1)[1]]
                schema = ((resp.get("content") or {}).get("application/json") or {}).get("schema")
                if schema is None:
                    continue                                    # described in words only
                refs = {schema.get("$ref"), *(s.get("$ref") for s in schema.get("allOf") or [])}
                assert refs & {"#/components/schemas/Error", "#/components/schemas/DbQueryError"}, (method, path, code)
    err = spec["components"]["schemas"]["Error"]
    assert set(err["required"]) == {"detail", "code", "request_id"} and err["properties"]["detail"]["type"] == "string"
