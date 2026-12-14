"""Database explorer (api/dbexplorer.py): every /db route against the CS-A catalogue in the test database, through
the read-only login. The security tests are the point of the file: what the public query console can reach is
decided by PostgreSQL (db/migrations/001_explorer.sql), and each refusal is checked here (A-DB-01 to A-DB-03)."""
import json
import os
import re
import time
from decimal import Decimal
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")

from api import dbexplorer as dx
from db import connect as dbc
from validation import cs_a_production as csp

TABLES = {"audit_log", "bom", "bom_item", "cf", "exchange", "exchange_candidate", "flow", "grid_scenario",
          "impact_category", "process", "provenance", "release", "review_item", "source", "submission", "vehicle"}


@pytest.fixture(scope="module")
def owner():
    url = os.environ.get("TEST_DATABASE_URL")          # never the dev database: the fixture wipes it
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    try:
        c = psycopg.connect(url, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("test database not reachable")
    from db.seed.seed import seed_reference, seed_sources
    from ingestion import vault
    from ingestion.templates_loader import load_bom_template, load_process_template
    dbc.reset_schema(c)                                 # applies db/migrations too: reader login and its grants
    for t in csp.templates():
        load_process_template(c, t)
    seed_reference(c)
    seed_sources(c)
    for v in csp.vehicles():
        load_bom_template(c, v)
    vault.ensure(c)                                     # schema vault exists, so "the reader cannot see it" is real
    yield c
    c.close()


@pytest.fixture(scope="module")
def cl(owner):
    from fastapi.testclient import TestClient

    from api.main import app
    mp = pytest.MonkeyPatch()
    mp.setattr(dx, "reader", lambda: dbc.reader_connect(os.environ["TEST_DATABASE_URL"], connect_timeout=10))
    dx.clear_cache()
    yield TestClient(app)
    mp.undo()
    dx.clear_cache()


def _count(owner, table: str) -> int:
    return owner.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


# ---------------------------------------------------------------- tables and schema
def test_tables_lists_every_public_table_with_true_counts(cl, owner):
    r = cl.get("/db/tables")
    assert r.status_code == 200
    got = {t["name"]: t for t in r.json()}
    assert set(got) == TABLES                           # and nothing from schema vault
    for name in ("process", "exchange", "flow", "provenance", "source", "vehicle", "bom_item", "cf"):
        assert got[name]["rows"] == _count(owner, name) > 0
    assert got["process"]["label_column"] == "name" and got["source"]["label_column"] == "title"
    assert got["process"]["primary_key"] == ["id"] and got["cf"]["primary_key"] == ["impact_category_id", "flow_id"]
    assert "flow" in got["exchange"]["links_out"] and "exchange" in got["process"]["links_in"]
    assert all(t["description"] for t in got.values())


def test_table_schema_comes_from_the_catalogue(cl):
    t = cl.get("/db/tables/exchange").json()
    cols = {c["name"]: c for c in t["columns"]}
    assert cols["amount"]["type"] == "double precision" and cols["amount"]["category"] == "number"
    assert "unit of the flow" in cols["amount"]["description"]      # COMMENT ON COLUMN (004_upgrade.sql)
    assert cols["provider_process_id"]["nullable"] and not cols["process_id"]["nullable"]
    assert {(f["columns"][0], f["table"]) for f in t["foreign_keys"]} == {
        ("flow_id", "flow"), ("process_id", "process"), ("provenance_id", "provenance"),
        ("provider_process_id", "process")}
    assert [r["table"] for r in t["referenced_by"]] == ["exchange_candidate"]
    assert any("dqi_reliability" in c["definition"] for c in t["checks"])
    assert any(i["primary"] for i in t["indexes"])
    assert cl.get("/db/tables/nope").status_code == 404
    assert cl.get("/db/tables/entry").status_code == 404              # vault.entry is not a public table


def test_schema_relations_match_the_tables(cl):
    s = cl.get("/db/schema").json()
    names = {t["name"] for t in s["tables"]}
    assert names == TABLES
    assert all(r["from_table"] in names and r["to_table"] in names for r in s["relations"])
    assert {"from_table": "bom", "to_table": "vehicle"}.items() <= next(
        r for r in s["relations"] if r["from_table"] == "bom").items()


# ---------------------------------------------------------------- rows
def test_rows_filter_sort_page(cl, owner):
    n = owner.execute("SELECT count(*) FROM process WHERE year = 2023 AND gapfill_level <= 2").fetchone()[0]
    r = cl.get("/db/tables/process/rows", params={"filter": ["year:eq:2023", "gapfill_level:lte:2"],
                                                  "sort": "-gapfill_level,name", "columns": "id,name,gapfill_level"})
    b = r.json()
    assert r.status_code == 200 and b["total"] == n == len(b["rows"]) and b["columns"] == ["id", "name", "gapfill_level"]
    keys = [(-x["gapfill_level"], x["name"]) for x in b["rows"]]
    assert keys == sorted(keys)
    assert all(x["_pk"] == x["id"] for x in b["rows"])
    # paging is stable and complete: the pages are the whole list, in order, with no repeats
    whole = [x["id"] for x in cl.get("/db/tables/process/rows", params={"limit": 500, "sort": "year"}).json()["rows"]]
    paged = []
    for off in range(0, len(whole), 7):
        paged += [x["id"] for x in cl.get("/db/tables/process/rows",
                                          params={"limit": 7, "offset": off, "sort": "year"}).json()["rows"]]
    assert paged == whole and len(set(whole)) == len(whole) == _count(owner, "process")


@pytest.mark.parametrize("flt,sql", [
    ("gapfill_level:ne:4", "gapfill_level IS DISTINCT FROM 4"),
    ("tech_route:null", "tech_route IS NULL"),
    ("tech_route:notnull", "tech_route IS NOT NULL"),
    ("tech_route:ne:Bayer", "tech_route IS DISTINCT FROM 'Bayer'"),           # NULL rows count as "not Bayer"
    ("name:contains:ALUMIN", "name ILIKE '%alumin%'"),
    ("id:starts:steel-", "id LIKE 'steel-%'"),
    ("gapfill_level:in:1,2", "gapfill_level IN (1, 2)"),
    ('id:in:["alumina-bayer-in-2023","nope"]', "id = 'alumina-bayer-in-2023'"),
    ("reference_amount:gt:1", "reference_amount > 1"),
    ("is_synthetic:eq:false", "NOT is_synthetic"),
    ("created_at:gte:2000-01-01", "created_at >= '2000-01-01'"),
])
def test_rows_filter_operators(cl, owner, flt, sql):
    want = owner.execute(f"SELECT count(*) FROM process WHERE {sql}").fetchone()[0]
    r = cl.get("/db/tables/process/rows", params={"filter": flt, "limit": 1})
    assert r.status_code == 200, r.text
    assert r.json()["total"] == want


def test_rows_wildcards_in_text_are_literal(cl):
    assert cl.get("/db/tables/process/rows", params={"filter": "name:contains:%"}).json()["total"] == 0
    assert cl.get("/db/tables/process/rows", params={"q": "_____"}).json()["total"] == 0


def test_rows_free_text_and_bad_requests(cl):
    assert cl.get("/db/tables/process/rows", params={"q": "bayer"}).json()["total"] >= 1
    for params, code in (({"filter": "year:eq:abc"}, 422), ({"filter": "nope:eq:1"}, 422),
                         ({"filter": "year:like:1"}, 422), ({"filter": "year"}, 422), ({"sort": "nope"}, 422),
                         ({"columns": "id,nope"}, 422), ({"limit": 0}, 422), ({"offset": -1}, 422),
                         ({"offset": 99999999999999999999}, 422),
                         ({"filter": "id:in:[1"}, 422), ({"filter": "year:in:a,b"}, 422)):
        r = cl.get("/db/tables/process/rows", params=params)
        assert r.status_code == code and r.json()["code"] == "invalid_input", params      # 422: an invalid value
        assert not re.search(r"syntax for type|out of range|bigint", r.json()["detail"]), params
    assert cl.get("/db/tables/nope/rows").status_code == 404
    assert cl.get("/db/tables/process/rows", params={"limit": 9999}).json()["limit"] == dx.PAGE_MAX


def test_rows_identifiers_are_never_sql(cl, owner):
    before = _count(owner, "process")
    for bad in ('id"; DROP TABLE process; --', "id; select 1", 'id" OR 1=1 --'):
        assert cl.get("/db/tables/process/rows", params={"sort": bad}).status_code == 422
        assert cl.get("/db/tables/process/rows", params={"columns": bad}).status_code == 422
        assert cl.get("/db/tables/process/rows", params={"filter": f"{bad}:eq:1"}).status_code == 422
        assert cl.get(f"/db/tables/{bad}/rows").status_code in (422, 404)
    r = cl.get("/db/tables/process/rows", params={"filter": "id:eq:x' OR '1'='1"})
    assert r.status_code == 200 and r.json()["total"] == 0
    assert _count(owner, "process") == before


def test_rows_csv_and_json_download(cl, owner):
    r = cl.get("/db/tables/cf/rows", params={"format": "csv"})
    lines = r.text.strip().splitlines()
    assert r.headers["content-type"].startswith("text/csv") and "cf.csv" in r.headers["content-disposition"]
    assert lines[0] == "impact_category_id,flow_id,value" and len(lines) == 1 + _count(owner, "cf")
    assert int(r.headers["x-total-count"]) == _count(owner, "cf")
    r = cl.get("/db/tables/bom_item/rows", params={"download": "true"})
    assert "bom_item.json" in r.headers["content-disposition"]
    assert len(r.json()["rows"]) == _count(owner, "bom_item") > dx.PAGE_DEFAULT        # a download is the whole view


def test_csv_cells_cannot_be_formulas():
    assert dx._csv_cell("=HYPERLINK(1)") == "'=HYPERLINK(1)" and dx._csv_cell("@x") == "'@x"
    assert dx._csv_cell(-1.5) == -1.5 and dx._csv_cell("steel") == "steel"
    assert dx._csv_cell({"a": 1}) == '{"a": 1}'


# ---------------------------------------------------------------- one record
def test_record_links_referrers_and_history(cl, owner):
    pid = "alumina-bayer-in-2023"
    r = cl.get(f"/db/tables/process/rows/{pid}", params={"related": 1})
    b = r.json()
    assert r.status_code == 200 and b["pk"] == pid and b["record"]["tech_route"] == "Bayer" and b["label"]
    assert b["links"] == [{"columns": ["reference_flow"], "table": "flow", "pk": "alumina",
                           "label": owner.execute("SELECT name FROM flow WHERE id = 'alumina'").fetchone()[0]}]
    ref = {(x["table"], x["columns"][0]): x for x in b["referenced_by"]}
    n = owner.execute("SELECT count(*) FROM exchange WHERE process_id = %s", (pid,)).fetchone()[0]
    assert ref[("exchange", "process_id")]["count"] == n > 0 and len(ref[("exchange", "process_id")]["rows"]) == 1
    # history: the ETL load names this process in a comma-separated object_id of type 'submission' (A-DB-05)
    assert any(h["action"] == "load_template" and pid in h["object_id"].split(",") for h in b["history"])


def test_record_composite_key_and_missing(cl, owner):
    cat, flow = owner.execute("SELECT impact_category_id, flow_id FROM cf LIMIT 1").fetchone()
    b = cl.get(f"/db/tables/cf/rows/{cat}|{flow}").json()
    assert b["pk"] == f"{cat}|{flow}" and {x["table"] for x in b["links"]} == {"flow", "impact_category"}
    assert cl.get(f"/db/tables/cf/rows/{cat}").status_code == 404
    assert cl.get("/db/tables/process/rows/nope").status_code == 404
    assert cl.get("/db/tables/exchange/rows/abc").status_code == 404        # not a number: no such record, not a 500
    assert cl.get("/db/tables/exchange/rows/1 OR 1=1").status_code == 404


def test_profile(cl, owner):
    b = cl.get("/db/tables/process/profile", params={"top": 3}).json()
    cols = {c["name"]: c for c in b["columns"]}
    assert b["rows"] == _count(owner, "process")
    assert cols["id"]["distinct"] == cols["id"]["filled"] == b["rows"]
    lo, hi = owner.execute("SELECT min(year), max(year) FROM process").fetchone()
    assert (cols["year"]["min"], cols["year"]["max"]) == (lo, hi)
    top = owner.execute("SELECT gapfill_level, count(*) FROM process GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 1").fetchone()
    assert cols["gapfill_level"]["top"][0] == {"value": top[0], "count": top[1]}
    assert len(cols["name"]["top"]) == 3 and "min" not in cols["name"]


# ---------------------------------------------------------------- search (A-DB-04)
def test_search_substring_words_and_spelling(cl):
    exact = cl.get("/db/search", params={"q": "Bayer"}).json()
    top = exact["groups"][0]
    assert top["results"][0]["score"] == 1.0 and any("bayer" in m["snippet"].lower() for m in top["results"][0]["matches"])
    assert "process" in {g["table"] for g in exact["groups"]}
    words = cl.get("/db/search", params={"q": "primary aluminium", "tables": "process"}).json()
    assert words["groups"][0]["results"][0]["pk"] == "aluminium-primary-in-2023"
    assert words["groups"][0]["results"][0]["score"] == 0.9            # every word present, not adjacent
    typo = cl.get("/db/search", params={"q": "alumnium"}).json()
    found = {g["table"]: g for g in typo["groups"]}
    assert "process" in found and "flow" in found
    assert all(0.5 <= r["score"] < 1 for g in typo["groups"] for r in g["results"])
    assert cl.get("/db/search", params={"q": "alumnium", "fuzzy": "false"}).json()["total"] == 0
    assert cl.get("/db/search", params={"q": "zzzzqqqq"}).json() == {"q": "zzzzqqqq", "fuzzy": True, "total": 0,
                                                                     "groups": []}


def test_search_skips_link_columns_and_limits(cl):
    # exchange.process_id repeats a process id: the process is found in its own table, not 130 exchange rows
    b = cl.get("/db/search", params={"q": "aluminium-primary-in-2023"}).json()
    assert "exchange" not in {g["table"] for g in b["groups"]}
    one = cl.get("/db/search", params={"q": "steel", "limit": 1, "tables": "process,flow"}).json()
    assert {g["table"] for g in one["groups"]} <= {"process", "flow"}
    assert all(len(g["results"]) == 1 and g["hits"] >= 1 for g in one["groups"])
    assert cl.get("/db/search", params={"q": "a"}).status_code == 422
    assert cl.get("/db/search", params={"q": "  a  "}).status_code == 422          # the same rule, the same answer
    assert cl.get("/db/search", params={"q": "steel", "tables": "nope"}).status_code == 404
    assert cl.get("/db/search", params={"q": "100%"}).status_code == 200          # % is text, not a pattern


# ---------------------------------------------------------------- stats
def test_stats_counts_sums_and_buckets(cl, owner):
    b = cl.get("/db/stats", params={"table": "process", "group_by": "gapfill_level"}).json()
    want = dict(owner.execute("SELECT gapfill_level, count(*) FROM process GROUP BY 1").fetchall())
    assert {r["keys"][0]: r["value"] for r in b["rows"]} == want and b["groups"] == len(want) and not b["truncated"]
    assert [r["value"] for r in b["rows"]] == sorted(want.values(), reverse=True)
    bom = owner.execute("SELECT id FROM bom ORDER BY id LIMIT 1").fetchone()[0]
    b = cl.get("/db/stats", params={"table": "bom_item", "group_by": "component", "measure": "sum",
                                    "column": "mass_kg", "filter": f"bom_id:eq:{bom}", "limit": 1000}).json()
    total = owner.execute("SELECT sum(mass_kg) FROM bom_item WHERE bom_id = %s", (bom,)).fetchone()[0]
    assert sum(r["value"] for r in b["rows"]) == pytest.approx(total)
    two = cl.get("/db/stats", params={"table": "exchange", "group_by": "direction,dqi_reliability",
                                      "order": "key"}).json()
    assert sum(r["value"] for r in two["rows"]) == _count(owner, "exchange")
    assert [r["keys"] for r in two["rows"]] == sorted(r["keys"] for r in two["rows"])
    day = cl.get("/db/stats", params={"table": "audit_log", "group_by": "at", "bucket": "day"}).json()
    assert sum(r["value"] for r in day["rows"]) == _count(owner, "audit_log")
    assert all(r["keys"][0].endswith("T00:00:00+05:30") for r in day["rows"])          # India time (A-DB-06)
    cut = cl.get("/db/stats", params={"table": "process", "group_by": "id", "limit": 2}).json()
    assert cut["truncated"] and len(cut["rows"]) == 2 and cut["groups"] == _count(owner, "process")


def test_stats_date_buckets_are_india_time(cl, owner):
    """A-DB-06: 19:00 UTC on 31 March is 00:30 on 1 April in India, so it counts on 1 April and in April."""
    rows = [("2031-03-31 18:00:00+00", "late"), ("2031-03-31 19:00:00+00", "early")]     # 23:30 and 00:30 IST
    ids = [owner.execute("INSERT INTO audit_log (actor, action, object_type, object_id, at) "
                         "VALUES ('tz-test', %s, 'tz-test', 'tz-test', %s) RETURNING id", (a, at)).fetchone()[0]
           for at, a in rows]
    try:
        only = {"table": "audit_log", "group_by": "at", "filter": "actor:eq:tz-test", "order": "key"}
        day = cl.get("/db/stats", params={**only, "bucket": "day"}).json()
        assert [(r["keys"][0], r["value"]) for r in day["rows"]] == [
            ("2031-03-31T00:00:00+05:30", 1), ("2031-04-01T00:00:00+05:30", 1)]
        month = cl.get("/db/stats", params={**only, "bucket": "month"}).json()
        assert [(r["keys"][0], r["value"]) for r in month["rows"]] == [
            ("2031-03-01T00:00:00+05:30", 1), ("2031-04-01T00:00:00+05:30", 1)]
        year = cl.get("/db/stats", params={**only, "bucket": "year", "group_by": "at,action"}).json()
        assert {tuple(r["keys"]) for r in year["rows"]} == {("2031-01-01T00:00:00+05:30", "late"),
                                                             ("2031-01-01T00:00:00+05:30", "early")}
    finally:
        owner.execute("DELETE FROM audit_log WHERE id = ANY(%s)", (ids,))


def test_group_keys_lead_back_to_their_rows_or_say_they_cannot(cl, owner):
    """The UI's click-through (web/src/db/shared.tsx exactFilter) writes a JSON key as JSON text, which the eq filter
    compares as JSON; a key with text cut short at 200 characters selects nothing, so the UI does not offer it."""
    values = [{"b": [1, "two"], "a": None}, {"note": "x" * 250}]
    ids = [owner.execute("INSERT INTO audit_log (actor, action, object_type, object_id, after) "
                         "VALUES ('key-test', 'k', 'key-test', 'key-test', %s) RETURNING id",
                         (json.dumps(v),)).fetchone()[0] for v in values]
    try:
        keys = [r["keys"][0] for r in cl.get("/db/stats", params={
            "table": "audit_log", "group_by": "after", "filter": "actor:eq:key-test"}).json()["rows"]]
        short = next(k for k in keys if "b" in k)
        cut = next(k for k in keys if "note" in k)
        assert cut["note"].endswith("…") and len(cut["note"]) == 201

        def hits(key):
            text = json.dumps(key, separators=(",", ":"), ensure_ascii=False)        # what JSON.stringify writes
            return cl.get("/db/tables/audit_log/rows", params={
                "filter": ["actor:eq:key-test", f"after:eq:{text}"]}).json()["total"]
        assert hits(short) == 1
        assert hits(cut) == 0
    finally:
        owner.execute("DELETE FROM audit_log WHERE id = ANY(%s)", (ids,))


def test_stats_bad_requests(cl):
    for params in ({"table": "process", "group_by": "nope"}, {"table": "process", "group_by": "id,name,year"},
                   {"table": "process", "group_by": "year", "measure": "sum"},
                   {"table": "process", "group_by": "year", "measure": "sum", "column": "name"},
                   {"table": "process", "group_by": ""}):
        assert cl.get("/db/stats", params=params).status_code == 422, params
    assert cl.get("/db/stats", params={"table": "nope", "group_by": "id"}).status_code == 404
    assert cl.get("/db/stats", params={"table": "process", "group_by": "year", "measure": "drop"}).status_code == 422


# ---------------------------------------------------------------- graph
def test_graph_follows_links_both_ways(cl, owner):
    vid = owner.execute("SELECT id FROM vehicle ORDER BY id LIMIT 1").fetchone()[0]
    g = cl.get("/db/graph", params={"table": "vehicle", "pk": vid, "depth": 2, "fanout": 5}).json()
    ids = {n["id"] for n in g["nodes"]}
    assert g["root"] == f"vehicle/{vid}" and len(ids) == len(g["nodes"])
    assert all(e["source"] in ids and e["target"] in ids for e in g["edges"])          # no dangling edge
    by_table = {}
    for n in g["nodes"]:
        by_table.setdefault(n["table"], []).append(n)
    bom = by_table["bom"][0]
    assert {"source": bom["id"], "target": g["root"], "column": "vehicle_id"} in g["edges"]   # holder -> referred
    items = owner.execute("SELECT count(*) FROM bom_item WHERE bom_id = %s", (bom["pk"],)).fetchone()[0]
    assert len(by_table["bom_item"]) == 5 and bom["more"] == {"bom_item.bom_id": items - 5}  # fan-out is reported
    assert all(n["depth"] <= 2 for n in g["nodes"]) and by_table["vehicle"][0]["expanded"]
    assert not any(n["expanded"] for n in by_table["bom_item"])                         # the outer ring is not expanded
    one = cl.get("/db/graph", params={"table": "vehicle", "pk": vid}).json()
    assert {n["table"] for n in one["nodes"]} <= {"vehicle", "bom", "provenance"}
    assert cl.get("/db/graph", params={"table": "vehicle", "pk": "nope"}).status_code == 404
    assert cl.get("/db/graph", params={"table": "vehicle", "pk": vid, "depth": 9}).status_code == 422


def test_graph_is_capped(cl, owner, monkeypatch):
    monkeypatch.setattr(dx, "GRAPH_MAX_NODES", 10)
    fid = owner.execute("SELECT flow_id FROM exchange GROUP BY 1 ORDER BY count(*) DESC LIMIT 1").fetchone()[0]
    g = cl.get("/db/graph", params={"table": "flow", "pk": fid, "depth": 3, "fanout": 100}).json()
    ids = {n["id"] for n in g["nodes"]}
    assert g["truncated"] and len(ids) == 10 and all(e["source"] in ids and e["target"] in ids for e in g["edges"])


# ---------------------------------------------------------------- activity
def test_activity_lists_the_log_with_targets(cl, owner):
    b = cl.get("/db/activity", params={"limit": 500}).json()
    assert b["total"] == _count(owner, "audit_log") == len(b["entries"]) > 0
    assert [e["at"] for e in b["entries"]] == sorted((e["at"] for e in b["entries"]), reverse=True)
    load = next(e for e in b["entries"] if e["action"] == "load_template" and e["object_type"] == "submission")
    assert {t["table"] for t in load["targets"]} == {"process"}
    assert {t["pk"] for t in load["targets"]} == set(load["object_id"].split(","))
    bom = next(e for e in b["entries"] if e["object_type"] == "bom")
    assert bom["targets"] and bom["targets"][0]["table"] == "vehicle" and bom["targets"][0]["label"]
    pid = load["object_id"].split(",")[0]
    one = cl.get("/db/activity", params={"object_id": pid, "action": "load_template"}).json()
    assert one["total"] >= 1 and all(pid in e["object_id"].split(",") for e in one["entries"])
    assert cl.get("/db/activity", params={"actor": "nobody"}).json()["total"] == 0


# ---------------------------------------------------------------- query console (A-DB-03)
def _q(cl, sql: str, **kw):
    return cl.post("/db/query", json={"sql": sql, **kw})


@pytest.mark.parametrize("ex", dx.EXAMPLES, ids=lambda e: e["id"])
def test_every_example_query_runs(cl, ex):
    r = _q(cl, ex["sql"])
    assert r.status_code == 200, r.text
    assert r.json()["columns"] and ex["title"] and ex["description"]


def test_query_result_shape(cl, owner):
    b = _q(cl, "SELECT id, year, created_at, is_synthetic FROM process ORDER BY id LIMIT 3;").json()
    assert [c["name"] for c in b["columns"]] == ["id", "year", "created_at", "is_synthetic"]
    assert [c["type"] for c in b["columns"]] == ["text", "int4", "timestamptz", "bool"]
    assert b["row_count"] == 3 and not b["truncated"] and b["rows"][0][3] is False and b["elapsed_ms"] >= 0
    assert [r[0] for r in b["rows"]] == [r[0] for r in owner.execute("SELECT id FROM process ORDER BY id LIMIT 3")]
    # two columns with one name, a LIKE with %, a trailing comment, a WITH, VALUES and TABLE all work
    assert _q(cl, "SELECT p.id, f.id FROM process p JOIN flow f ON f.id = p.reference_flow LIMIT 1").status_code == 200
    assert _q(cl, "SELECT count(*) FROM process WHERE name LIKE '%India%' -- note").json()["rows"][0][0] > 0
    assert _q(cl, "/* a */ -- b\n WITH x AS (SELECT 1 AS a) SELECT a FROM x").json()["rows"] == [[1]]
    assert _q(cl, "VALUES (1, 'a'), (2, 'b')").json()["row_count"] == 2
    assert _q(cl, "TABLE impact_category").status_code == 200
    assert _q(cl, "(SELECT 1) UNION (SELECT 2) ORDER BY 1").json()["rows"] == [[1], [2]]


def test_query_caps_rows_and_cells(cl):
    b = _q(cl, "SELECT generate_series(1, 5000)").json()
    assert b["row_count"] == dx.QUERY_MAX_ROWS == len(b["rows"]) and b["truncated"]
    b = _q(cl, "SELECT generate_series(1, 5000)", limit=5).json()
    assert b["row_count"] == 5 and b["truncated"] and b["limit"] == 5
    assert not _q(cl, "SELECT generate_series(1, 5)", limit=5).json()["truncated"]
    assert _q(cl, "SELECT 1", limit=10 ** 9).json()["limit"] == dx.QUERY_MAX_ROWS
    cell = _q(cl, "SELECT repeat('x', 50000)").json()["rows"][0][0]
    assert len(cell) == dx.CELL_MAX + 1 and cell.endswith("…")
    odd = _q(cl, "SELECT 'NaN'::float8, 'Infinity'::float8, 12345678901234567890::numeric, 9007199254740993::bigint,"
                 " '{\"a\": [1, null]}'::jsonb, NULL, 1.5::numeric, '\\xdead'::bytea, ARRAY[1, 2]").json()["rows"][0]
    assert odd == ["NaN", "Infinity", "12345678901234567890", "9007199254740993", {"a": [1, None]}, None, 1.5,
                   "\\xdead", [1, 2]]
    json.dumps(odd, allow_nan=False)


def test_query_errors_point_at_the_mistake(cl):
    r = _q(cl, "SELECT id,\n nme FROM process")
    b = r.json()
    assert r.status_code == 400 and "nme" in b["detail"] and (b["line"], b["column"]) == (2, 2) and b["position"] == 12
    assert b["sqlstate"] == "42703" and "name" in b["hint"]
    assert "SELECT id,\n nme FROM process"[b["position"]:].startswith("nme")
    r = _q(cl, "SELECT 1/0")
    assert r.status_code == 400 and "division by zero" in r.json()["detail"].lower() and "position" not in r.json()
    assert r.json()["code"] == "query_error" and r.json()["request_id"]
    assert _q(cl, "SELEC 1").status_code == 400
    for body in ({}, {"sql": ""}, {"sql": "   "}, {"sql": 5}, {"sql": "SELECT 1", "limit": 0},
                 {"sql": "SELECT 1", "limit": "5"}, {"sql": "SELECT 1", "limit": True}):
        assert cl.post("/db/query", json=body).status_code == 422, body
    assert _q(cl, "SELECT '" + "x" * dx.QUERY_MAX_CHARS + "'").status_code == 422
    assert _q(cl, "SELECT 'a\x00b'").status_code == 422


WRITES = [
    "INSERT INTO flow (id, name, kind, unit) VALUES ('x', 'x', 'technosphere', 'kg')",
    "UPDATE process SET name = 'x'",
    "DELETE FROM process",
    "DROP TABLE process",
    "TRUNCATE process",
    "CREATE TABLE zz (a int)",
    "CREATE TEMP TABLE zz (a int)",
    "ALTER TABLE process ADD COLUMN zz int",
    "GRANT ALL ON process TO PUBLIC",
    "SET ROLE bharatlca",
    "SET statement_timeout = 0",
    "COPY process TO STDOUT",
    "COPY (SELECT 1) TO PROGRAM 'id'",
    "VACUUM",
    "DO $$ BEGIN DELETE FROM process; END $$",
    "CALL nothing()",
    "EXPLAIN ANALYZE DELETE FROM process",
    "WITH d AS (DELETE FROM process RETURNING 1) SELECT * FROM d",
    "WITH d AS (UPDATE process SET name = 'x' RETURNING 1) SELECT * FROM d",
    "WITH d AS (INSERT INTO flow (id, name, kind, unit) VALUES ('x', 'x', 'technosphere', 'kg') RETURNING 1) SELECT 1",
    "SELECT 1; DELETE FROM process",
    "SELECT 1; SELECT 2",
    "SELECT * INTO zz FROM process",
    "SELECT * FROM process FOR UPDATE",
    "SELECT nextval('exchange_id_seq')",
    "SELECT setval('exchange_id_seq', 1)",
    "SELECT lo_creat(-1)",
    "SELECT lo_from_bytea(0, 'x')",
    "SELECT pg_read_file('/etc/passwd')",
    "SELECT pg_ls_dir('.')",
    "SELECT * FROM pg_authid",
    "SELECT * FROM vault.entry",
    "SELECT count(*) FROM vault.entry",
    "SELECT pg_terminate_backend(pg_backend_pid())",
    "SELECT pg_cancel_backend(2147483000)",
    "SELECT count(pg_stat_get_backend_activity(s)) FROM pg_stat_get_backend_idset() s",
    "SELECT pg_stat_get_backend_client_addr(1)",
    "SELECT pg_try_advisory_lock(987654321)",
    "SELECT pg_advisory_lock(1, 2)",
    "SELECT set_config('role', 'bharatlca', false)",
    "SELECT pg_reload_conf()",
    "SELECT dblink('dbname=bharatlca', 'select 1')",
    "TABLE vault.entry",
    "VALUES ((SELECT count(*) FROM vault.entry))",
]


@pytest.mark.parametrize("pooler", ["off", "on"])
@pytest.mark.parametrize("sql", WRITES)
def test_query_console_refuses_everything_but_reading_public_tables(cl, owner, sql, pooler, monkeypatch):
    # "on" forces the code path of a transaction-mode pooler (A-DEP-04: no automatic prepared statements)
    monkeypatch.setenv("BHARATLCA_DB_POOLER", pooler)
    snapshot = lambda: owner.execute(
        """SELECT (SELECT count(*) FROM process), (SELECT count(*) FROM flow), (SELECT min(name) FROM process),
                  (SELECT count(*) FROM pg_tables WHERE tablename = 'zz'),
                  (SELECT count(*) FROM information_schema.columns WHERE column_name = 'zz'),
                  (SELECT last_value FROM exchange_id_seq), (SELECT count(*) FROM pg_largeobject_metadata)""").fetchone()
    before = snapshot()
    r = _q(cl, sql)
    assert r.status_code in (400, 503), (sql, r.status_code, r.text)
    assert "detail" in r.json()
    assert snapshot() == before, sql
    assert _q(cl, "SELECT 1").status_code == 200                                  # and the console still works


# Ways out of the read-only transaction, or into the next visitor's session through a pooler's shared server
# connection: each needs a second statement, a transaction command or a session setting.
ESCAPES = [
    "SELECT 1; COMMIT; BEGIN READ WRITE; SELECT lo_from_bytea(0, 'x'); COMMIT",
    "SELECT 1; COMMIT; SET statement_timeout = 0",
    "SELECT 1; COMMIT; SET default_transaction_read_only = off",
    "SELECT 1; COMMIT; SET SESSION CHARACTERISTICS AS TRANSACTION READ WRITE",
    "SELECT 1; COMMIT; SELECT set_config('statement_timeout', '0', false)",
    "SELECT 1 -- note\n; COMMIT; SET statement_timeout = 0",
    "/* x */ SELECT 1;\nEND;\nSET work_mem = '1GB'",
    "VALUES (1); ROLLBACK; SET search_path = pg_catalog",
    "SELECT 1; SELECT 2",
    "COMMIT",
    "BEGIN READ WRITE",
    "START TRANSACTION READ WRITE",
    "SET statement_timeout = 0",
    "SET SESSION CHARACTERISTICS AS TRANSACTION READ WRITE",
    "RESET ALL",
    "SELECT set_config('statement_timeout', '0', false)",                 # one SELECT: runs, then rolled back
    "SELECT set_config('default_transaction_read_only', 'off', false)",
]
SESSION = ("statement_timeout", "default_transaction_read_only", "work_mem", "search_path")


@pytest.mark.parametrize("pooler", ["off", "on"])
@pytest.mark.parametrize("sql", ESCAPES)
def test_query_console_runs_one_statement_and_leaves_the_session_as_it_was(cl, owner, sql, pooler, monkeypatch):
    """A-DB-03 one statement, on every path. Through a transaction-mode pooler the server connection outlives the
    request and serves the next visitor, so it is kept open here and inspected after the request."""
    monkeypatch.setenv("BHARATLCA_DB_POOLER", pooler)
    kept = dbc.reader_connect(os.environ["TEST_DATABASE_URL"], connect_timeout=10)
    assert (kept.prepare_threshold is None) == (pooler == "on")                  # the pooled path really is taken
    close, kept.close = kept.close, lambda: None
    monkeypatch.setattr(dx, "reader", lambda: kept)
    try:
        show = lambda: tuple(kept.execute(f"SHOW {s}").fetchone()[0] for s in SESSION)
        before = show()
        kept.rollback()
        lo = owner.execute("SELECT count(*) FROM pg_largeobject_metadata").fetchone()[0]
        r = _q(cl, sql)
        if sql.lstrip().upper().startswith("SELECT SET_CONFIG"):
            assert r.status_code == 200, r.text                                    # a read; its effect is undone
        else:
            assert r.status_code == 400, (sql, r.status_code, r.text)
        assert "Traceback" not in r.text
        assert show() == before, sql
        kept.rollback()
        assert owner.execute("SELECT count(*) FROM pg_largeobject_metadata").fetchone()[0] == lo
        r = _q(cl, "SELECT current_setting('transaction_read_only'), current_user")
        assert r.status_code == 200 and r.json()["rows"] == [["on", dbc.READER_ROLE]]
    finally:
        close()


def test_query_is_stopped_after_five_seconds(cl):
    t0 = time.perf_counter()
    r = _q(cl, "SELECT set_config('statement_timeout', '0', false), pg_sleep(30)")   # lifting the limit in-query fails
    took = time.perf_counter() - t0
    assert r.status_code == 400 and "5 seconds" in r.json()["detail"] and r.json()["sqlstate"] == "57014"
    assert dx.QUERY_TIMEOUT_S - 0.5 <= took < dx.WATCHDOG_S


# ---------------------------------------------------------------- the read-only login itself (A-DB-01)
def test_reader_login_is_a_plain_restricted_role(owner):
    r = owner.execute("""SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls, rolcanlogin,
                                rolconfig FROM pg_roles WHERE rolname = %s""", (dbc.READER_ROLE,)).fetchone()
    assert r[:6] == (False, False, False, False, False, True)
    conf = dict(x.split("=", 1) for x in r[6])
    assert conf["statement_timeout"] == "5s" and conf["default_transaction_read_only"] == "on"
    assert f"{dx.QUERY_TIMEOUT_S}s" == conf["statement_timeout"]              # the message and the limit agree
    grants = owner.execute("""SELECT DISTINCT privilege_type FROM information_schema.role_table_grants
                              WHERE grantee = %s""", (dbc.READER_ROLE,)).fetchall()
    assert grants == [("SELECT",)]


def test_reader_cannot_write_even_when_it_tries_to_lift_its_own_limits(owner):
    with dbc.reader_connect(os.environ["TEST_DATABASE_URL"], autocommit=True) as c:
        assert c.execute("SELECT current_user").fetchone()[0] == dbc.READER_ROLE
        c.execute("SET default_transaction_read_only = off")                # a login may change its own settings ...
        for sql, err in (("DELETE FROM process", psycopg.errors.InsufficientPrivilege),   # ... the grants still hold
                         ("INSERT INTO release VALUES ('x', 'x', 'x')", psycopg.errors.InsufficientPrivilege),
                         ("CREATE TABLE zz (a int)", psycopg.errors.InsufficientPrivilege),
                         ("CREATE TEMP TABLE zz (a int)", psycopg.errors.InsufficientPrivilege),
                         ("CREATE SCHEMA zz", psycopg.errors.InsufficientPrivilege),
                         ("SELECT * FROM vault.entry", psycopg.errors.InsufficientPrivilege),
                         ("SELECT lo_creat(-1)", psycopg.errors.InsufficientPrivilege),
                         ("SELECT nextval('exchange_id_seq')", psycopg.errors.InsufficientPrivilege),
                         ("SET ROLE bharatlca", psycopg.errors.InsufficientPrivilege),
                         ("SET SESSION AUTHORIZATION bharatlca", psycopg.errors.InsufficientPrivilege),
                         ("ALTER ROLE bharatlca_reader SUPERUSER", psycopg.errors.InsufficientPrivilege)):
            with pytest.raises(err):
                c.execute(sql)


MIGRATIONS = ["001_explorer.sql", "002_auth.sql", "003_settings.sql", "004_upgrade.sql", "005_reader_functions.sql"]


def test_migrations_are_repeatable_and_grant_nothing_new(owner):
    from db.migrate import apply
    assert apply(owner) == MIGRATIONS == apply(owner)
    owner.execute("CREATE TABLE secret_later (a int)")                       # a table added after the migration
    try:
        owner.execute("TRUNCATE schema_migrations")                           # every file runs again ...
        assert apply(owner) == MIGRATIONS
        with dbc.reader_connect(os.environ["TEST_DATABASE_URL"]) as c, pytest.raises(
                psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT * FROM secret_later")                           # ... and still grants it nothing
    finally:
        owner.execute("DROP TABLE secret_later")


# ---------------------------------------------------------------- what is public (A-DB-02)
def test_pending_submissions_and_their_log_are_not_public(cl, owner):
    dx.clear_cache()
    with owner.cursor() as cur:
        cur.execute("""INSERT INTO submission (submitter, template_kind, payload) VALUES
                       ('Private Person', 'process', '{"secret": "unreviewed"}') RETURNING id""")
        sid = cur.fetchone()[0]
        cur.execute("""INSERT INTO audit_log (actor, action, object_type, object_id) VALUES
                       ('Private Person', '1_template_submitted', 'submission', %s)""", (str(sid),))
    try:
        def public() -> str:
            return json.dumps([
                cl.get("/db/tables/submission/rows").json(), cl.get("/db/activity", params={"limit": 500}).json(),
                cl.get("/db/search", params={"q": "Private Person"}).json()["groups"],
                cl.get("/db/search", params={"q": "unreviewed"}).json()["groups"],
                _q(cl, "SELECT * FROM submission").json(), _q(cl, "SELECT * FROM audit_log").json(),
                _q(cl, "SELECT count(*) FROM submission").json(),
                cl.get("/db/stats", params={"table": "audit_log", "group_by": "actor"}).json(),
                cl.get("/db/tables/submission/profile").json()])
        assert "Private Person" not in public() and "unreviewed" not in public()
        assert cl.get(f"/db/tables/submission/rows/{sid}").status_code == 404
        assert next(t for t in cl.get("/db/tables").json() if t["name"] == "submission")["rows"] == 0
        for status in ("checks_passed", "rejected", "checks_failed"):
            owner.execute("UPDATE submission SET status = %s WHERE id = %s", (status, sid))
            assert "Private Person" not in public(), status
        owner.execute("UPDATE submission SET status = 'approved' WHERE id = %s", (sid,))   # reviewed: now public
        assert cl.get(f"/db/tables/submission/rows/{sid}").json()["record"]["submitter"] == "Private Person"
        assert any(h["action"] == "1_template_submitted"
                   for h in cl.get(f"/db/tables/submission/rows/{sid}").json()["history"])
        assert _count(owner, "audit_log") == cl.get("/db/activity").json()["total"]
    finally:
        owner.execute("DELETE FROM audit_log WHERE object_type = 'submission' AND object_id = %s", (str(sid),))
        owner.execute("DELETE FROM submission WHERE id = %s", (sid,))


def test_explorer_fails_closed_without_the_reader_login(cl, monkeypatch):
    def none():
        raise RuntimeError("the read-only database login is not configured: set DATABASE_READER_URL")
    monkeypatch.setattr(dx, "reader", none)
    for r in (cl.get("/db/tables"), cl.get("/db/tables/process/rows"), _q(cl, "SELECT 1"),
              cl.get("/db/search", params={"q": "steel"})):
        assert r.status_code == 503 and r.json()["code"] == "not_configured" and "set up" in r.json()["detail"]
        assert "DATABASE_READER_URL" not in r.text

    def down():
        raise psycopg.OperationalError('password authentication failed for user "bharatlca_reader"')
    monkeypatch.setattr(dx, "reader", down)
    r = cl.get("/db/tables")
    assert r.status_code == 503 and r.json()["code"] == "db_unavailable" and "db.migrate" not in r.text
    assert cl.get("/db/info").status_code == 200 and cl.get("/db/query/examples").status_code == 200


def test_reader_url_never_falls_back_to_the_read_write_login(monkeypatch):
    monkeypatch.delenv("DATABASE_READER_URL", raising=False)
    monkeypatch.delenv("BHARATLCA_READER_PASSWORD", raising=False)
    local = dbc.reader_url("postgresql://bharatlca:pw@db:5432/bharatlca")
    assert "user=bharatlca_reader" in local and "password=bharatlca_reader" in local and "dbname=bharatlca" in local
    assert "pw" not in local.replace("password=bharatlca_reader", "")
    assert dbc.reader_url("postgresql://owner:pw@ep-x.aws.neon.tech/db") is None       # hosted: must be explicit
    monkeypatch.setenv("DATABASE_URL", "postgresql://owner:pw@ep-x.aws.neon.tech/db")
    assert dbc.reader_url() is None
    with pytest.raises(RuntimeError):
        dbc.reader_connect()
    monkeypatch.setenv("DATABASE_READER_URL", "postgresql://r:s@ep-x.aws.neon.tech/db")
    assert dbc.reader_url() == "postgresql://r:s@ep-x.aws.neon.tech/db"
    monkeypatch.setenv("BHARATLCA_READER_PASSWORD", "strong")
    assert "password=strong" in dbc.reader_url("postgresql://bharatlca:pw@localhost/bharatlca")


def test_migrate_refuses_the_development_password_on_a_hosted_database(monkeypatch):
    from types import SimpleNamespace

    from db import migrate
    monkeypatch.delenv("BHARATLCA_READER_PASSWORD", raising=False)
    hosted = SimpleNamespace(info=SimpleNamespace(host="ep-x.aws.neon.tech"))
    with pytest.raises(migrate.MigrationError):
        migrate.reader_password(hosted)
    assert migrate.reader_password(SimpleNamespace(info=SimpleNamespace(host="db"))) == dbc.DEV_READER_PASSWORD
    monkeypatch.setenv("BHARATLCA_READER_PASSWORD", "strong")
    assert migrate.reader_password(hosted) == "strong"


# ---------------------------------------------------------------- helpers
def test_jsonable_is_safe_for_javascript():
    from datetime import UTC, date, datetime
    assert dx._jsonable(Decimal("2.5")) == 2.5 and dx._jsonable(Decimal(3)) == 3
    assert dx._jsonable(Decimal("NaN")) == "NaN" and dx._jsonable(float("-inf")) == "-Infinity"
    assert dx._jsonable(2 ** 53) == 2 ** 53 and dx._jsonable(2 ** 53 + 1) == str(2 ** 53 + 1)
    assert dx._jsonable(datetime(2026, 1, 2, tzinfo=UTC)) == "2026-01-02T00:00:00+00:00"
    assert dx._jsonable(date(2026, 1, 2)) == "2026-01-02" and dx._jsonable(True) is True
    assert dx._jsonable({"a": (1, float("nan"))}) == {"a": [1, "NaN"]}
    assert dx._jsonable("x" * 10, 4) == "xxxx…" and dx._jsonable(b"\x01\x02") == "\\x0102"


def test_every_table_and_column_has_plain_help_from_the_database(cl):
    """The help next to each table and column is the database's own COMMENT ON (A-DB-07), in plain words."""
    s = cl.get("/db/schema").json()
    jargon = ("PDF", "§", ".py", "/runs/", "N3", "N6", "N8", "A-", "CI check", "TODO")
    for t in s["tables"]:
        assert t["description"] and t["description"].endswith("."), t["name"]
        for c in t["columns"]:
            d = c["description"]
            assert d and d[0].isupper() or d.split(" ")[0] in ("technosphere", "input"), (t["name"], c["name"])
            assert not any(j in d for j in jargon), (t["name"], c["name"], d)
    cols = {c["name"]: c["description"] for c in next(t for t in s["tables"] if t["name"] == "exchange")["columns"]}
    assert cols["dqi_reliability"] == "How trustworthy the source is: 1 best, 5 worst."
    assert not hasattr(dx, "COLUMN_NOTES") and not hasattr(dx, "TABLE_DESCRIPTIONS")


def test_info_matches_the_limits(cl):
    b = cl.get("/db/info").json()
    assert b["query"] == {"timeout_s": 5, "max_rows": 1000, "max_chars": 20000, "max_cell_chars": 20000,
                          "read_only": True}
    assert b["page"]["max"] == 500 and "contains" in b["filter_ops"] and b["pk_separator"] == "|"


# ---------------------------------------------------------------- each layer on its own, and the contract
@pytest.mark.parametrize("sql", WRITES)
def test_postgres_refuses_writes_without_the_keyword_check(cl, owner, sql, monkeypatch):
    """The first-word check in the route is a courtesy message. With it switched off, the cursor wrapper, the
    read-only transaction and the login's grants must refuse the same statements on their own."""
    monkeypatch.setattr(dx, "_ALLOWED_FIRST", ("",))                # "".startswith: every statement passes the check
    snapshot = lambda: owner.execute(
        """SELECT (SELECT count(*) FROM process), (SELECT count(*) FROM flow), (SELECT min(name) FROM process),
                  (SELECT count(*) FROM pg_tables WHERE tablename = 'zz'),
                  (SELECT count(*) FROM information_schema.columns WHERE column_name = 'zz'),
                  (SELECT last_value FROM exchange_id_seq), (SELECT count(*) FROM pg_largeobject_metadata)""").fetchone()
    before = snapshot()
    r = _q(cl, sql)
    assert r.status_code in (400, 503), (sql, r.status_code, r.text)
    assert "only SELECT queries run here" not in r.json()["detail"]          # PostgreSQL said no, not the route
    assert snapshot() == before, sql


def test_reader_cannot_write_through_a_plain_statement_either(owner):
    """The third layer alone: no cursor wrapper, no read-only transaction, only the grants."""
    with dbc.reader_connect(os.environ["TEST_DATABASE_URL"], autocommit=True) as c:
        c.execute("SET default_transaction_read_only = off")
        before = _count(owner, "process")
        for sql in WRITES:
            if sql.startswith(("SELECT 1;", "COPY process TO STDOUT", "SET statement_timeout", "VACUUM")):
                continue                    # harmless without the wrapper: two reads, a read, own setting, a no-op
            with pytest.raises(psycopg.Error):
                c.execute(sql).fetchall()
        assert _count(owner, "process") == before


@pytest.mark.parametrize("sql", [
    "SELECT query FROM pg_stat_activity", "SELECT pg_cancel_backend(1)", "select PG_TERMINATE_BACKEND(1)",
    "SELECT pg_stat_get_backend_activity(1)", "SELECT pg_try_advisory_lock(1)", "SELECT pg_advisory_lock_shared(1, 2)",
    "SELECT pg_advisory_unlock(1)", "SELECT * FROM pg_locks", 'SELECT "pg_cancel_backend"(1)',
    "SELECT query_to_xml('select pg_can' || 'cel_backend(1)', true, false, '')", 'SELECT U&"pg\\005fcancel_backend"(1)',
])
def test_console_refuses_session_functions_before_the_database(cl, sql, monkeypatch):
    """A-DB-12: refused by the API itself, so it also holds where the database keeps these functions open (Neon)."""
    from api import dbexplorer

    def never(*a, **k):
        raise AssertionError("the query reached the database")
    monkeypatch.setattr(dbexplorer, "_Session", never)
    r = cl.post("/db/query", json={"sql": sql})
    assert r.status_code == 400 and r.json()["code"] == "closed_function", r.text
    assert r.json()["line"] == 1 and r.json()["column"] >= 1


def test_console_still_runs_ordinary_queries_and_the_migration_lock_name(cl):
    r = cl.post("/db/query", json={"sql": "SELECT count(*) FROM process WHERE name NOT LIKE 'pg_x%'"})
    assert r.status_code == 200, r.text


def test_visitors_cannot_read_each_others_queries(owner):
    with dbc.reader_connect(os.environ["TEST_DATABASE_URL"], autocommit=True) as a, \
            dbc.reader_connect(os.environ["TEST_DATABASE_URL"], autocommit=True) as b:
        a.execute("SELECT 'visitor-a-secret-query'")
        for sql in ("SELECT query FROM pg_stat_activity", "SELECT * FROM pg_stat_get_activity(NULL)"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                b.execute(sql)


def test_row_rules_do_not_restrict_other_logins(owner):
    """RLS is on for submission and audit_log; only the reader is narrowed. A login that is not the owner (as the
    API's login may be on a hosted database) still reads and writes every row it has the table privilege for."""
    owner.execute("DROP ROLE IF EXISTS zz_writer")
    owner.execute("CREATE ROLE zz_writer")
    try:
        owner.execute("GRANT USAGE ON SCHEMA public TO zz_writer")
        owner.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON submission, audit_log TO zz_writer")
        owner.execute("GRANT USAGE ON SEQUENCE submission_id_seq TO zz_writer")
        with psycopg.connect(os.environ["TEST_DATABASE_URL"], autocommit=True) as c:
            c.execute("SET ROLE zz_writer")
            sid = c.execute("""INSERT INTO submission (submitter, template_kind, payload)
                               VALUES ('w', 'process', '{}') RETURNING id""").fetchone()[0]
            assert c.execute("SELECT status FROM submission WHERE id = %s", (sid,)).fetchone() == ("submitted",)
            assert c.execute("UPDATE submission SET status = 'rejected' WHERE id = %s", (sid,)).rowcount == 1
            assert c.execute("SELECT count(*) FROM audit_log").fetchone()[0] == _count(owner, "audit_log")
            assert c.execute("DELETE FROM submission WHERE id = %s", (sid,)).rowcount == 1
    finally:
        owner.execute("DROP OWNED BY zz_writer")
        owner.execute("DROP ROLE zz_writer")


def test_connection_errors_do_not_leak_the_server(cl, monkeypatch):
    def down():
        raise psycopg.OperationalError('connection to server at "secret-host.example" (10.1.2.3), port 5432 failed: '
                                       'FATAL:  password authentication failed for user "bharatlca_reader"')
    monkeypatch.setattr(dx, "reader", down)
    text = cl.get("/db/tables").text + _q(cl, "SELECT 1").text
    assert "secret-host" not in text and "10.1.2.3" not in text and "password authentication" not in text

    def busy():
        raise psycopg.OperationalError('FATAL:  too many connections for role "bharatlca_reader"')
    monkeypatch.setattr(dx, "reader", busy)
    r = cl.get("/db/tables")
    assert r.status_code == 503 and "busy" in r.json()["detail"] and "bharatlca_reader" not in r.text


def test_query_error_position_is_in_the_text_as_submitted(cl):
    sql = "\n\n   -- find it\n  SELECT id,\n         nme\n  FROM process  ;  \n"
    b = _q(cl, sql).json()
    assert sql[b["position"]:].startswith("nme") and (b["line"], b["column"]) == (5, 10)


def test_search_snippet_shows_the_match(cl, owner):
    src = owner.execute("SELECT id FROM source ORDER BY id LIMIT 1").fetchone()[0]
    span = "filler words " * 60 + "the zebra crossed near a quartz marker"
    pid = owner.execute("""INSERT INTO provenance (source_id, quoted_span, extractor) VALUES (%s, %s, 'manual')
                           RETURNING id""", (src, span)).fetchone()[0]
    try:
        def snippets(q: str) -> list[str]:
            b = cl.get("/db/search", params={"q": q, "tables": "provenance", "limit": 50, "fuzzy": "false"}).json()
            return [m["snippet"] for r in b["groups"][0]["results"] if r["pk"] == str(pid) for m in r["matches"]]
        assert any("quartz marker" in s for s in snippets("quartz marker"))      # far beyond the first 200 characters
        assert any("zebra" in s or "quartz" in s for s in snippets("quartz zebra"))   # all words, not adjacent
    finally:
        owner.execute("DELETE FROM provenance WHERE id = %s", (pid,))


def test_rows_repeated_column_names_are_returned_once(cl):
    r = cl.get("/db/tables/process/rows", params={"columns": "id,id,name", "format": "csv", "limit": 1})
    assert r.text.splitlines()[0] == "id,name"


def test_migrations_apply_inside_a_transaction_too(owner):
    from db.migrate import apply
    with psycopg.connect(os.environ["TEST_DATABASE_URL"]) as c:                    # not autocommit
        assert apply(c) == MIGRATIONS
        c.commit()
    with dbc.reader_connect(os.environ["TEST_DATABASE_URL"]) as c:
        assert c.execute("SELECT count(*) FROM process").fetchone()[0] > 0


def _contract():
    yaml = pytest.importorskip("yaml")
    return yaml.safe_load((Path(__file__).resolve().parents[1] / "contracts" / "api" / "openapi.yaml").read_text())


def test_contract_lists_exactly_the_routes_and_parameters(cl):
    spec, live = _contract(), cl.app.openapi()["paths"]
    mine = {p for p in spec["paths"] if p.startswith("/db")}
    assert mine == {p for p in live if p.startswith("/db")}
    for p in mine:
        for method, op in spec["paths"][p].items():
            declared = {(x.get("name") or spec["components"]["parameters"][x["$ref"].rsplit("/", 1)[1]]["name"])
                        for x in op.get("parameters", [])}
            assert declared == {x["name"] for x in live[p][method].get("parameters", [])}, (p, method)


def test_responses_match_the_contract(cl, owner):
    """Every /db response is validated against the schema the contract (contracts/api/openapi.yaml) declares for
    it: the dashboard's types are generated from that file."""
    jsonschema = pytest.importorskip("jsonschema")
    from referencing import Registry, Resource
    from referencing.jsonschema import DRAFT202012
    spec = _contract()
    registry = Registry().with_resource("urn:contract", Resource(contents=spec, specification=DRAFT202012))

    def check(r, path: str, method: str = "get"):
        code = str(r.status_code)
        resp = spec["paths"][path][method]["responses"][code]
        if "$ref" in resp:
            resp = spec["components"]["responses"][resp["$ref"].rsplit("/", 1)[1]]
        schema = resp["content"]["application/json"]["schema"]
        ref = {"$ref": "urn:contract" + schema["$ref"]} if "$ref" in schema else _absolute(schema)
        errors = sorted(jsonschema.Draft202012Validator(ref, registry=registry).iter_errors(r.json()),
                        key=lambda e: list(e.absolute_path))
        assert not errors, (path, code, [f"{list(e.absolute_path)}: {e.message}" for e in errors[:5]])

    def _absolute(node):
        if isinstance(node, dict):
            return {k: ("urn:contract" + v if k == "$ref" and isinstance(v, str) and v.startswith("#") else _absolute(v))
                    for k, v in node.items()}
        return [_absolute(x) for x in node] if isinstance(node, list) else node

    cat, flow = owner.execute("SELECT impact_category_id, flow_id FROM cf LIMIT 1").fetchone()
    vid = owner.execute("SELECT id FROM vehicle ORDER BY id LIMIT 1").fetchone()[0]
    check(cl.get("/db/info"), "/db/info")
    check(cl.get("/db/tables"), "/db/tables")
    check(cl.get("/db/schema"), "/db/schema")
    check(cl.get("/db/query/examples"), "/db/query/examples")
    for t in sorted(TABLES):
        check(cl.get(f"/db/tables/{t}"), "/db/tables/{table}")
        check(cl.get(f"/db/tables/{t}/rows", params={"limit": 5}), "/db/tables/{table}/rows")
        check(cl.get(f"/db/tables/{t}/profile"), "/db/tables/{table}/profile")
    check(cl.get("/db/tables/nope"), "/db/tables/{table}")
    check(cl.get("/db/tables/process/rows", params={"filter": "year:eq:abc"}), "/db/tables/{table}/rows")
    check(cl.get("/db/tables/process/rows/alumina-bayer-in-2023"), "/db/tables/{table}/rows/{pk}")
    check(cl.get(f"/db/tables/cf/rows/{cat}|{flow}"), "/db/tables/{table}/rows/{pk}")
    check(cl.get("/db/tables/process/rows/nope"), "/db/tables/{table}/rows/{pk}")
    check(cl.get("/db/search", params={"q": "alumnium"}), "/db/search")
    check(cl.get("/db/search", params={"q": "primary aluminium"}), "/db/search")
    check(cl.get("/db/stats", params={"table": "process", "group_by": "tech_route,year"}), "/db/stats")
    check(cl.get("/db/stats", params={"table": "audit_log", "group_by": "at", "bucket": "day"}), "/db/stats")
    check(cl.get("/db/stats", params={"table": "exchange", "group_by": "direction", "measure": "avg",
                                      "column": "amount"}), "/db/stats")
    check(cl.get("/db/stats", params={"table": "process", "group_by": "nope"}), "/db/stats")
    check(cl.get("/db/graph", params={"table": "vehicle", "pk": vid, "depth": 2}), "/db/graph")
    check(cl.get("/db/graph", params={"table": "vehicle", "pk": "nope"}), "/db/graph")
    check(cl.get("/db/activity", params={"limit": 500}), "/db/activity")
    for ex in dx.EXAMPLES:
        check(_q(cl, ex["sql"]), "/db/query", "post")
    check(_q(cl, "SELECT NULL, 1.5, 'x', now(), '{}'::jsonb, ARRAY[1]"), "/db/query", "post")
    check(_q(cl, "SELECT id,\n nme FROM process"), "/db/query", "post")
    check(_q(cl, "DELETE FROM process"), "/db/query", "post")
    check(_q(cl, "SELECT 1/0"), "/db/query", "post")


# ---------------------------------------------------------------- names of people in the change history (A-DB-11)
@pytest.mark.parametrize("role, sees_names", [("guest", False), ("user", False), ("editor", True), ("admin", True)])
def test_people_in_the_history_are_named_for_editors_and_admins_only(cl, owner, monkeypatch, role, sees_names):
    from api import auth
    from api.main import app
    who = {"id": None if role == "guest" else 7, "email": None, "name": "x", "role": role}
    monkeypatch.setitem(app.dependency_overrides, auth.require_session, lambda: who)
    sid = owner.execute("SELECT id FROM source ORDER BY id LIMIT 1").fetchone()[0]
    rows = [("Mask Person", "signoff_source"), ("Mask Person", "load_template"), ("etl:mask.loader", "load_template")]
    ids = [owner.execute("INSERT INTO audit_log (actor, action, object_type, object_id) VALUES (%s, %s, 'source', %s) "
                         "RETURNING id", (a, act, sid)).fetchone()[0] for a, act in rows]
    try:
        mine = set(ids)
        expect = (["Mask Person", "Mask Person", "etl:mask.loader"] if sees_names
                  else ["A reviewer", "A contributor", "etl:mask.loader"])
        act = cl.get("/db/activity", params={"object_id": sid, "limit": 500}).json()["entries"]
        assert [e["actor"] for e in sorted((e for e in act if e["id"] in mine), key=lambda e: e["id"])] == expect
        hist = cl.get(f"/db/tables/source/rows/{sid}").json()["history"]
        assert [h["actor"] for h in sorted((h for h in hist if h["id"] in mine), key=lambda h: h["id"])] == expect
        page = cl.get("/db/tables/audit_log/rows", params={"filter": f"id:in:{','.join(map(str, ids))}",
                                                           "sort": "id"}).json()
        assert [r["actor"] for r in page["rows"]] == expect
        csv_text = cl.get("/db/tables/audit_log/rows", params={"filter": f"id:in:{','.join(map(str, ids))}",
                                                               "format": "csv"}).text
        one = cl.get(f"/db/tables/audit_log/rows/{ids[0]}").json()["record"]
        assert one["actor"] == expect[0]
        found = cl.get("/db/search", params={"q": "Mask Person", "tables": "audit_log"}).json()
        by_name = cl.get("/db/activity", params={"actor": "Mask Person"}).json()
        machine = cl.get("/db/activity", params={"actor": "etl:mask.loader"}).json()
        assert machine["total"] == 1 and machine["entries"][0]["actor"] == "etl:mask.loader"
        if sees_names:
            assert by_name["total"] == 2 and "Mask Person" in csv_text and found["total"] >= 2
        else:
            assert by_name == {"total": 0, "limit": 50, "offset": 0, "entries": []}
            assert found["groups"] == []
            for text in (json.dumps(act), json.dumps(hist), json.dumps(page), csv_text, json.dumps(one)):
                assert "Mask Person" not in text
    finally:
        owner.execute("DELETE FROM audit_log WHERE id = ANY(%s)", (ids,))


def test_masked_actor_words_match_the_web():
    """The same words as web/src/db/read.ts actorOf for someone who may not see names."""
    assert dx.masked_actor("Ayyam", "signoff_source") == "A reviewer"
    assert dx.masked_actor("Ayyam", "1_template_submitted") == "A contributor"
    assert dx.masked_actor("Ayyam", "load_template") == "A contributor"
    assert dx.masked_actor("Ayyam", None) == "A reviewer"
    assert dx.masked_actor("etl:ingestion.etl.brsr", "load_template") == "etl:ingestion.etl.brsr"
    assert dx.masked_actor("system", "x") == "system"
    assert dx.masked_actor("n3", "n3_approved") == "n3" and dx.masked_actor("someone", "n3_extracted") == "someone"
    assert dx.masked_actor("someone", "n3_approved") == "A reviewer"
    assert dx.names_visible({"role": "editor"}) and not dx.names_visible({"role": "user"}) and not dx.names_visible(None)
