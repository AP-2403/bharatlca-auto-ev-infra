"""GET /showcase (api/routers/meta.py): the one data answer that needs no session, for the public landing page (A-AUTH-07).

It is built from the same functions as the routes it stands for, so it must equal what they answer. Runs against the
local database, like tests/test_auth.py."""
import json

import psycopg
import pytest

pytest.importorskip("fastapi")


@pytest.fixture
def cl():
    from fastapi.testclient import TestClient

    from api import main
    from db.connect import connect
    try:
        with connect() as c, c.cursor() as cur:
            cur.execute("SELECT 1 FROM process LIMIT 1")
            if cur.fetchone() is None:
                pytest.skip("the database holds no processes")
    except psycopg.Error as e:
        pytest.skip(f"no database: {e}")
    main.clear_showcase()
    yield TestClient(main.app)
    main.clear_showcase()


def test_shape_and_the_same_answers_as_the_routes(cl):
    s = cl.get("/showcase")
    assert s.status_code == 200
    s = s.json()
    assert set(s) == {"tables", "sources", "preview", "trace"}
    assert s["tables"] == cl.get("/db/tables").json()
    assert s["sources"] == cl.get("/sources").json()
    assert s["preview"] == cl.get("/db/tables/process/rows", params={
        "limit": 6, "columns": "id,name,tech_route,gapfill_level", "sort": "gapfill_level,id"}).json()
    assert len(s["preview"]["rows"]) <= 6 and s["preview"]["columns"] == ["id", "name", "tech_route", "gapfill_level"]
    if s["trace"] is not None:
        assert s["trace"] == cl.get(f"/provenance/exchange/{s['trace']['exchange_id']}").json()


def test_the_trace_is_the_first_signed_off_value(cl):
    from db.connect import connect
    with connect() as c, c.cursor() as cur:
        cur.execute("""SELECT min(e.id) FROM exchange e WHERE e.provenance_id = (
                         SELECT min(id) FROM provenance
                         WHERE approver IS NOT NULL AND quoted_span IS NOT NULL AND page IS NOT NULL)""")
        want = cur.fetchone()[0]
    got = cl.get("/showcase").json()["trace"]
    assert (got and got["exchange_id"]) == want
    if got:
        pv = got["provenance"]
        assert pv["approver"] and pv["quoted_span"] and pv["page"]


def test_no_trace_when_nothing_is_signed_off(cl, monkeypatch):
    from api import dbexplorer, main
    real = dbexplorer.rows
    monkeypatch.setattr(dbexplorer, "rows", lambda table, **k: (
        {**real(table, **k), "rows": []} if table == "provenance" else real(table, **k)))
    assert cl.get("/showcase").json()["trace"] is None
    main.clear_showcase()


def test_kept_for_five_minutes(cl, monkeypatch):
    from api.routers import meta as main
    first = cl.get("/showcase").json()
    calls = []
    build = main._showcase_build
    monkeypatch.setattr(main, "_showcase_build", lambda: calls.append(1) or build())
    assert cl.get("/showcase").json() == first and calls == []          # from memory
    assert main.SHOWCASE_TTL_S == 300
    t, data = main._showcase_cache
    main._showcase_cache = (t - 301, data)                               # five minutes and a second later
    assert cl.get("/showcase").json() == first and calls == [1]          # read again
    assert cl.get("/showcase").status_code == 200 and calls == [1]      # and kept again


def test_a_part_that_fails_is_null_and_not_kept(cl, monkeypatch):
    from fastapi import HTTPException

    from api import dbexplorer
    from api.routers import meta as main

    def down():
        raise HTTPException(503, "the read-only database login cannot connect")
    real = dbexplorer.tables
    monkeypatch.setattr(dbexplorer, "tables", down)
    r = cl.get("/showcase")
    s = r.json()
    assert s["tables"] is None and s["sources"]                          # the rest still shows
    assert main._showcase_cache is None
    assert r.headers["cache-control"] == "no-store" and "etag" not in r.headers   # nor kept by a browser or a CDN
    monkeypatch.setattr(dbexplorer, "tables", real)
    r = cl.get("/showcase")
    assert r.json()["tables"]                                            # the next visitor gets it all
    assert r.headers["cache-control"] == "public, max-age=300" and r.headers["etag"]


@pytest.mark.real_auth
def test_answers_without_a_session_and_holds_nothing_private(cl):
    from db.connect import connect
    with connect() as c, c.cursor() as cur:
        cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema IN ('vault', 'auth')")
        private_tables = {n for (n,) in cur.fetchall()}
    r = cl.get("/showcase")
    assert r.status_code == 200 and not cl.cookies                       # no session asked for, none made
    s = r.json()
    names = {t["name"] for t in s["tables"]}
    assert names and not names & {"app_user", "app_session", *private_tables}
    text = json.dumps(s).lower()
    # (the source register names the vault's published aggregates as a source; that entry is public)
    for private in ("password", "token_hash", "google_sub", "app_session", "app_user", "@"):
        assert private not in text, private
    assert cl.get("/db/tables").status_code == 401                      # only the showcase is open


def test_matches_the_contract(cl):
    """The dashboard's types come from contracts/api/openapi.yaml (components.schemas.Showcase)."""
    from pathlib import Path
    yaml = pytest.importorskip("yaml")
    jsonschema = pytest.importorskip("jsonschema")
    from referencing import Registry, Resource
    from referencing.jsonschema import DRAFT202012

    from api import auth
    spec = yaml.safe_load((Path(__file__).resolve().parents[1] / "contracts" / "api" / "openapi.yaml").read_text())
    registry = Registry().with_resource("urn:contract", Resource(contents=spec, specification=DRAFT202012))
    v = jsonschema.Draft202012Validator({"$ref": "urn:contract#/components/schemas/Showcase"}, registry=registry)
    errors = [f"{list(e.absolute_path)}: {e.message}" for e in v.iter_errors(cl.get("/showcase").json())]
    assert not errors, errors[:5]
    assert spec["paths"]["/showcase"]["get"]["security"] == []
    no_session = spec["components"]["responses"]["NoSession"]["content"]["application/json"]["example"]
    assert no_session == {"detail": auth.NO_SESSION}
