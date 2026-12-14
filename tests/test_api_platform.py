"""The API's platform layer: one error shape, request ids, security and cache headers, gzip, the body limit, the
CORS switch, connection pools, readiness, the precomputed data-gap ranking and bounded caches
(api/errors.py, api/middleware.py, db/connect.py, api/main.py, api/service.py; docs/api_conventions.md)."""
from __future__ import annotations

import json
import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    from api import main
    return TestClient(main.app)


def _envelope(r, status: int, code: str | None = None) -> dict:
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith("application/json")
    body = r.json()
    assert isinstance(body["detail"], str) and body["detail"].endswith(".")
    assert body["code"] == code if code else body["code"]
    assert body["request_id"] == r.headers["x-request-id"]
    return body


# ---------------------------------------------------------------- the error envelope (A-API-01)
@pytest.mark.real_auth
def test_unknown_address_and_no_session_use_the_envelope(client):
    _envelope(client.get("/no/such/place"), 404, "not_found")
    body = _envelope(client.get("/states"), 401, "not_signed_in")
    assert body["detail"] == "Sign in to see the data. A guest sign-in is enough to read."


def test_invalid_query_values_give_fields_not_the_pydantic_list(client):
    r = client.get("/vehicles/x/components", params={"reference_year": "abc"})
    body = _envelope(r, 422, "invalid_input")
    assert body["detail"] == "Some values are not valid."
    assert body["fields"] == [{"path": "reference_year", "message": "Enter a whole number."}]
    assert '"input"' not in json.dumps(body) and "int_parsing" not in json.dumps(body) and "loc" not in body


def test_a_body_that_is_not_json_is_400(client):
    r = client.post("/assess", content=b"{not json", headers={"content-type": "application/json"})
    _envelope(r, 400, "bad_json")


def test_map_with_a_word_for_a_year_is_422_not_500(client):
    body = _envelope(client.post("/map", json={"metric": "x", "year": "abc"}), 422, "invalid_input")
    assert body["fields"] == [{"path": "year", "message": "Enter a whole number."}]


@pytest.mark.parametrize("exc, shown", [
    (TypeError("unhashable type: 'list'"), "Some values are not valid."),
    (KeyError("vehicle_id"), "Some values are not valid."),
    (ValueError("invalid literal for int() with base 10: 'abc'"), "Some values are not valid."),
    (ValueError("could not convert string to float: 'x'"), "Some values are not valid."),
    (ValueError("eol_mode must be 'cutoff' or 'cff'"), "Choose cutoff or cff for the end-of-life method."),
    (ValueError("unknown scenario 'x'"), "Some values are not valid."),           # code words never pass
    (ValueError("Choose a state from the list."), "Choose a state from the list."),   # a sentence passes
])
def test_engine_errors_never_show_python_text(client, monkeypatch, exc, shown):
    from api import service

    def boom(*_a, **_k):
        raise exc
    monkeypatch.setattr(service, "vehicles", boom)
    r = client.get("/vehicles")
    assert r.status_code == 422 and r.json()["detail"] == shown and r.json()["code"] == "invalid_input"


def test_an_unhandled_error_is_a_json_500_with_the_request_id(client, monkeypatch):
    from api import service

    def boom(*_a, **_k):
        raise RuntimeError("secret internals /app/api/service.py")
    monkeypatch.setattr(service, "vehicles", boom)
    r = client.get("/vehicles", headers={"X-Request-ID": "report-1234"})
    body = _envelope(r, 500, "internal")
    assert body["request_id"] == "report-1234" and "secret" not in r.text and "service.py" not in r.text


def test_a_lost_database_is_503_not_500(client, monkeypatch):
    import psycopg

    from api.routers import quality

    def down(*_a, **_k):
        raise psycopg.OperationalError("connection to server at 10.0.0.1 failed: password for bharatlca")
    monkeypatch.setattr(quality, "connect", down)
    body = _envelope(client.get("/quality/summary"), 503, "db_unavailable")
    assert "10.0.0.1" not in body["detail"] and "bharatlca" not in body["detail"]


def test_guard_sits_inside_cors_so_the_browser_can_read_a_500():
    """The order of the real stack (outer first), and a small app built the same way."""
    from starlette.middleware.cors import CORSMiddleware

    from api import main, middleware, ratelimit
    order = [m.cls for m in main.app.user_middleware]
    assert order.index(middleware.RequestContext) < order.index(CORSMiddleware) < order.index(ratelimit.RateLimit) \
        < order.index(middleware.Guard)
    mini = FastAPI()

    @mini.get("/boom")
    def boom():
        raise RuntimeError("x")
    mini.add_middleware(middleware.Guard)
    mini.add_middleware(CORSMiddleware, allow_origins=["http://web.test"], allow_credentials=True)
    mini.add_middleware(middleware.RequestContext)
    r = TestClient(mini).get("/boom", headers={"Origin": "http://web.test"})
    assert r.status_code == 500 and r.json()["code"] == "internal"
    assert r.headers["access-control-allow-origin"] == "http://web.test"


def test_rate_limit_answers_use_the_envelope():
    from api import ratelimit as rl
    inner = FastAPI()

    @inner.post("/assess")
    def assess():
        return {}
    app = rl.RateLimit(inner, rl.Config(True, {"query": (1, 60.0), "db": (1, 60.0), "engine": (1, 60.0)}))
    c = TestClient(app)
    assert c.post("/assess").status_code == 200
    r = c.post("/assess")
    assert r.status_code == 429
    body = r.json()
    assert body["code"] == "too_many_requests" and body["retry_after"] >= 1 and "request_id" in body


# ---------------------------------------------------------------- headers (A-API-02, A-API-03)
def test_every_answer_has_an_id_and_security_headers(client):
    r = client.get("/health")
    assert len(r.headers["x-request-id"]) == 16
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert r.headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert r.headers["cross-origin-resource-policy"] == "same-site"
    assert r.headers["cache-control"] == "no-store"
    assert "strict-transport-security" not in r.headers
    assert "content-security-policy" not in client.get("/docs").headers        # the docs page loads scripts


def test_request_ids_are_kept_only_when_they_look_like_ids(client):
    assert client.get("/health", headers={"X-Request-ID": "abc-12345678"}).headers["x-request-id"] == "abc-12345678"
    assert client.get("/health", headers={"X-Request-ID": "<script>"}).headers["x-request-id"] != "<script>"


def test_hsts_only_over_https(client, monkeypatch):
    monkeypatch.delenv("BHARATLCA_COOKIE_SECURE", raising=False)
    r = client.get("/health", headers={"X-Forwarded-Proto": "https"})
    assert r.headers["strict-transport-security"] == "max-age=31536000; includeSubDomains"


def test_read_mostly_answers_carry_an_etag_and_answer_304(client):
    r = client.get("/states")
    assert r.status_code == 200 and r.headers["cache-control"] == "private, max-age=300"     # needs a session
    assert client.get("/meta/release").headers["cache-control"] == "public, max-age=300"   # public route
    tag = r.headers["etag"]
    assert tag.startswith('W/"')
    again = client.get("/states", headers={"If-None-Match": tag})
    assert again.status_code == 304 and again.content == b"" and again.headers["etag"] == tag
    assert client.get("/states", headers={"If-None-Match": 'W/"other"'}).status_code == 200


def test_large_answers_are_gzipped(client):
    r = client.get("/states", headers={"Accept-Encoding": "gzip"})
    assert len(r.content) > 1024 and r.headers.get("content-encoding") == "gzip"
    small = client.get("/health", headers={"Accept-Encoding": "gzip"})
    assert "content-encoding" not in small.headers


# ---------------------------------------------------------------- body limit (A-API-04)
def test_bodies_over_64_kb_are_refused(client):
    big = json.dumps({"email": "a@b.org", "password": "x" * 70_000})
    _envelope(client.post("/auth/login", content=big, headers={"content-type": "application/json"}), 413, "too_large")

    def chunks():                                     # no Content-Length: counted while it is read
        for _ in range(20):
            yield b"x" * 8192
    r = client.post("/assess", content=chunks(), headers={"content-type": "application/json"})
    _envelope(r, 413, "too_large")


def test_template_uploads_keep_their_own_larger_limit(client):
    payload = json.dumps({"kind": "process", "payload": {"note": "x" * 100_000}})
    r = client.post("/contribute/check", content=payload, headers={"content-type": "application/json"})
    assert r.status_code != 413


# ---------------------------------------------------------------- CORS switch
def test_dev_cors_only_when_switched_on(monkeypatch):
    from starlette.middleware.cors import CORSMiddleware

    from api import main

    def preflight(opts):
        app = FastAPI()

        @app.get("/x")
        def x():
            return {}
        app.add_middleware(CORSMiddleware, **opts)
        return TestClient(app).options("/x", headers={"Origin": "http://localhost:5173",
                                                      "Access-Control-Request-Method": "GET"})
    monkeypatch.delenv("BHARATLCA_DEV_CORS", raising=False)
    off = main.cors_options()
    assert off["allow_origin_regex"] is None
    assert preflight(off).headers.get("access-control-allow-origin") is None
    monkeypatch.setenv("BHARATLCA_DEV_CORS", "on")
    on = main.cors_options()
    assert preflight(on).headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert on["allow_methods"] == ["GET", "POST", "PUT", "PATCH", "DELETE"]
    assert "X-Request-ID" in on["expose_headers"]


# ---------------------------------------------------------------- connection pools (A-DEP-08)
def _pid(c) -> int:
    return c.execute("SELECT pg_backend_pid()").fetchone()[0]


def test_pools_lend_the_same_connection_and_switch_with_the_url(authdb, monkeypatch):
    pytest.importorskip("psycopg_pool")
    from db import connect as dbc
    try:
        assert set(dbc.open_pools()) == {"writer", "reader"}
        pids = set()
        for _ in range(6):                                        # borrowed again and again, not new each time
            with dbc.connect() as a:
                pids.add(_pid(a))
                assert a.autocommit
        assert len(pids) <= 2
        r = dbc.reader_session()
        assert r.execute("SELECT current_user").fetchone()[0] == dbc.READER_ROLE
        r.execute("SELECT set_config('application_name', 'left-behind', false)")
        r.rollback()
        r.execute("SET application_name = 'left-behind'")
        r.commit()
        dbc.give_back(r)
        again = dbc.reader_session()
        assert again.execute("SHOW application_name").fetchone()[0] != "left-behind"     # DISCARD ALL
        again.rollback()
        dbc.give_back(again)
        rpids = set()
        for _ in range(6):            # the reset keeps the connection (a failed reset would throw it away each time)
            r = dbc.reader_session()
            r.read_only = True
            rpids.add(_pid(r))
            r.rollback()
            dbc.give_back(r)
        assert len(rpids) <= 2
        assert dbc.pool_stats()["writer"]["size"] >= 1
        monkeypatch.setenv("DATABASE_URL", authdb.url + "?application_name=other")      # another URL: no pool
        with dbc.connect() as other:
            assert not getattr(other, "_pool", None)
    finally:
        dbc.close_pools()
    assert dbc.pool_stats() == {}


def test_orm_rollback_and_pool_handoff(authdb):
    from sqlalchemy import func, select

    from db import connect as dbc
    from db.orm import Session, User

    try:
        dbc.open_pools()
        with pytest.raises(RuntimeError, match="cancel"), Session.begin() as db:
            db.add(User(email="rollback@example.org", name="Rollback", role="user"))
            db.flush()
            raise RuntimeError("cancel")
        # More checkouts than the pool limit exercise close_returns and the autocommit reset.
        for _ in range(12):
            with Session.begin() as db:
                assert db.scalar(select(func.count()).select_from(User)) == 0
            with dbc.connect() as conn:
                assert conn.autocommit
                assert conn.execute("SELECT count(*) FROM auth.app_user").fetchone() == (0,)
    finally:
        dbc.close_pools()


def test_without_open_pools_connections_are_direct(authdb):
    from db import connect as dbc
    dbc.close_pools()
    c = dbc.connect()
    assert not getattr(c, "_pool", None)
    c.close()


def test_the_lifespan_opens_and_closes_the_pools(authdb, monkeypatch):
    pytest.importorskip("psycopg_pool")
    from api import main
    from db import connect as dbc
    monkeypatch.setenv("BHARATLCA_DB_POOL", "on")
    monkeypatch.setenv("BHARATLCA_WARM", "off")
    with TestClient(main.app) as c:
        assert set(dbc.pool_stats()) == {"writer", "reader"}
        assert c.get("/health/ready").json()["pools"]["writer"]["size"] >= 1
    assert dbc.pool_stats() == {}


# ---------------------------------------------------------------- readiness
def test_ready_when_the_database_answers(authdb, client):
    r = client.get("/health/ready")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == "ready" and d["db"] == d["reader"] == d["migrations"] == "ok"
    assert isinstance(d["engine_warm"], bool)


@pytest.mark.real_auth
def test_not_ready_without_a_database_and_needs_no_session(client, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody:nothing@127.0.0.1:1/none")
    monkeypatch.delenv("DATABASE_READER_URL", raising=False)
    r = client.get("/health/ready")
    body = _envelope(r, 503, "not_ready")
    assert body["status"] == "not_ready" and body["db"] == "down"
    assert "127.0.0.1" not in r.text and "nobody" not in r.text


# ---------------------------------------------------------------- one session lookup per request
@pytest.mark.real_auth
def test_one_session_lookup_per_request(authdb, monkeypatch):
    from api import auth
    c = authdb.client()
    assert c.post("/auth/guest").status_code == 200
    calls = []
    real = auth._lookup
    monkeypatch.setattr(auth, "_lookup", lambda *a: calls.append(1) or real(*a))
    assert c.get("/contribute").status_code == 200              # require_session, then the viewer check
    assert len(calls) == 1


# ---------------------------------------------------------------- data-gap ranking, precomputed (A-G-08)
def test_gaps_are_read_from_the_built_file(client, tmp_path, monkeypatch):
    rec = {"case_study": "CS-A", "built_at": "2026-01-01T00:00:00.000Z",
           "ranking": [{"rank": i, "parameter": f"p{i}", "priority": 1.0 / i, "sobol_total": 0.5, "dqi": 3.0,
                        "cost_class": 2, "suggested_source": "s"} for i in range(1, 6)]}
    (tmp_path / "gaps_CS-A.json").write_text(json.dumps(rec))
    monkeypatch.setenv("BHARATLCA_GAPS_DIR", str(tmp_path))
    monkeypatch.setattr("engine.sensitivity.cs_a_gaps", lambda *a: pytest.fail("ran the Sobol job in a request"))
    r = client.get("/quality/gaps", params={"top": 3})
    assert r.status_code == 200 and [g["parameter"] for g in r.json()] == ["p1", "p2", "p3"]


def test_gaps_not_built_is_503(client, tmp_path, monkeypatch):
    from api import service
    monkeypatch.setenv("BHARATLCA_GAPS_DIR", str(tmp_path))
    monkeypatch.setattr(service, "SHIPPED_GAPS", tmp_path)
    body = _envelope(client.get("/quality/gaps"), 503, "not_ready")
    assert "not built yet" in body["detail"]


def test_shipped_gap_files_match_the_engine_shape():
    from api import service
    for case in service.GAP_CASES:
        f = service.SHIPPED_GAPS / f"gaps_{case}.json"
        assert f.is_file(), f"run python -m scripts.build_gaps ({f.name} is missing)"
        rec = json.loads(f.read_text())
        assert rec["case_study"] == case and rec["ranking"]
        assert set(rec["ranking"][0]) >= {"parameter", "priority", "sobol_total", "dqi", "cost_class"}


def test_rebuild_is_off_under_pytest_and_runs_in_another_process(monkeypatch):
    from api import service
    monkeypatch.delenv("BHARATLCA_GAPS_REBUILD", raising=False)
    assert service.rebuild_gaps() == "off"
    started = []

    class FakePopen:
        def __init__(self, args, **kw):
            started.append(args)

        def poll(self):
            return None
    monkeypatch.setenv("BHARATLCA_GAPS_REBUILD", "on")
    monkeypatch.setattr(service.subprocess, "Popen", FakePopen)
    monkeypatch.setattr(service, "_gaps_proc", None)
    monkeypatch.setenv("BHARATLCA_GAPS_DIR", os.path.join(os.environ.get("TMPDIR", "/tmp"), "bharatlca-gaps-test"))
    assert service.rebuild_gaps() == "started"
    assert service.rebuild_gaps() == "running"                     # never two at once
    assert started[0][1:3] == ["-m", "scripts.build_gaps"]


# ---------------------------------------------------------------- bounded caches
def test_caches_keyed_by_request_values_are_bounded():
    from api import auth, service
    assert service._system.cache_parameters()["maxsize"] == 8
    assert service._fuel_dq.cache_parameters()["maxsize"] == 32
    assert service._compare_recent.cache_parameters()["maxsize"] == 16      # A-DEP-11
    assert service.unc._intensities.cache_parameters()["maxsize"] == service.unc.Q_CACHE   # n_runs, seed from the body
    auth.reset_limits()
    try:
        old = auth.FAIL_KEYS_MAX
        auth.FAIL_KEYS_MAX = 50
        for i in range(200):
            auth._failed(f"ip:10.0.0.{i}")
        assert len(auth._fails) <= 51
    finally:
        auth.FAIL_KEYS_MAX = old
        auth.reset_limits()


# ---------------------------------------------------------------- JSON logs
def test_access_log_is_one_json_line_with_the_request_id(client, caplog):
    import logging

    from api.middleware import JsonFormatter
    with caplog.at_level(logging.INFO, logger="bharatlca.access"):
        client.get("/health", headers={"X-Request-ID": "trace-12345678"})
    rec = [r for r in caplog.records if r.name == "bharatlca.access"][-1]
    line = json.loads(JsonFormatter().format(rec))
    assert line["request_id"] == "trace-12345678" and line["path"] == "/health" and line["status"] == 200
    assert line["ts"].endswith("Z") and isinstance(line["ms"], float)


def test_compare_takes_each_grid_scenario_once_and_only_known_ones():
    from api import service
    assert service._grid_scenarios(None) == ["slow", "planned", "accelerated"]
    assert service._grid_scenarios(["planned"] * 50 + ["slow"]) == ["planned", "slow"]
    alts = [{"label": "a", "vehicle_id": "x", "scenario": {}}, {"label": "b", "vehicle_id": "y", "scenario": {}}]
    with pytest.raises(ValueError, match="Unknown grid scenario"):
        service.compare(alts, ["planned", "historical"], 1)
    with pytest.raises(ValueError):
        service.compare(alts, "planned", 1)
