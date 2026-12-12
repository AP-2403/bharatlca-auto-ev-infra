"""Deployment pieces (docs/deploy.md): pooler-safe connections (db/connect.py, A-DEP-04), the Secure session cookie
behind a TLS proxy (api/auth.py, A-AUTH-06), the hosted entry point (api/hosted.py) and the Neon loader's guards
(scripts/neon_load.py). Only the loader's refusal of a database that holds data uses PostgreSQL (a throwaway database
next to $TEST_DATABASE_URL); the rest need none."""
import json
import os
from pathlib import Path

import pytest

from db import connect as dbc

ROOT = Path(__file__).resolve().parents[1]

NEON_DIRECT = "postgresql://owner:pw@ep-calm-moon-123456.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
NEON_POOLED = "postgresql://owner:pw@ep-calm-moon-123456-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"


# ---------------------------------------------------------------- db/connect.py
def test_pooler_detection(monkeypatch):
    monkeypatch.delenv("BHARATLCA_DB_POOLER", raising=False)
    assert dbc.is_pooled(NEON_POOLED)
    assert not dbc.is_pooled(NEON_DIRECT)
    assert dbc.is_pooled("postgresql://u:p@aws-0-ap-south-1.pooler.supabase.com:6543/postgres")
    assert not dbc.is_pooled("postgresql://bharatlca:bharatlca@db:5432/bharatlca")
    assert not dbc.is_pooled("host=/var/run/postgresql dbname=x")
    assert not dbc.is_pooled("not a conninfo ===")
    assert dbc.connect_kwargs(NEON_POOLED) == {"prepare_threshold": None}
    assert dbc.connect_kwargs(NEON_DIRECT) == {}


def test_pooler_flag_overrides(monkeypatch):
    monkeypatch.setenv("BHARATLCA_DB_POOLER", "on")
    assert dbc.is_pooled("postgresql://u@localhost/x")
    monkeypatch.setenv("BHARATLCA_DB_POOLER", "off")
    assert not dbc.is_pooled(NEON_POOLED)


def test_connections_pass_the_pooler_setting(monkeypatch):
    seen = []
    monkeypatch.setattr(dbc.psycopg, "connect", lambda u, **kw: seen.append((u, kw)))
    monkeypatch.delenv("BHARATLCA_DB_POOLER", raising=False)
    monkeypatch.setenv("DATABASE_URL", NEON_POOLED)
    monkeypatch.setenv("DATABASE_READER_URL", NEON_POOLED.replace("owner:pw", "bharatlca_reader:pw"))
    dbc.connect()
    dbc.reader_connect(connect_timeout=10)
    assert seen[0][1] == {"autocommit": True, "prepare_threshold": None}
    assert seen[1][1] == {"prepare_threshold": None, "connect_timeout": 10}
    monkeypatch.setenv("DATABASE_URL", "postgresql://bharatlca:bharatlca@db:5432/bharatlca")
    monkeypatch.delenv("DATABASE_READER_URL")
    dbc.connect(autocommit=False)
    assert seen[2][1] == {"autocommit": False}                       # local database: psycopg's defaults


# ---------------------------------------------------------------- api/auth.py: Secure cookie
def _request(scheme="http", headers=()):
    from starlette.requests import Request
    return Request({"type": "http", "method": "POST", "path": "/auth/guest", "scheme": scheme, "server": ("x", 80),
                    "headers": [(k.lower().encode(), v.encode()) for k, v in headers], "query_string": b""})


@pytest.mark.parametrize("scheme,headers,secure", [
    ("http", [], False),
    ("https", [], True),
    ("http", [("X-Forwarded-Proto", "https")], True),
    ("http", [("X-Forwarded-Proto", "HTTPS")], True),
    ("http", [("X-Forwarded-Proto", "https, http")], True),          # the client-facing hop comes first
    ("http", [("X-Forwarded-Proto", "http")], False),
    ("http", [("Forwarded", "for=203.0.113.7;proto=https;host=example.org")], True),
    ("http", [("Forwarded", "for=203.0.113.7;proto=http")], False),
])
def test_secure_cookie_behind_tls_proxy(monkeypatch, scheme, headers, secure):
    pytest.importorskip("fastapi")
    from api import auth
    monkeypatch.delenv("BHARATLCA_COOKIE_SECURE", raising=False)
    assert auth.secure_cookie(_request(scheme, headers)) is secure


def test_secure_cookie_override(monkeypatch):
    pytest.importorskip("fastapi")
    from api import auth
    monkeypatch.setenv("BHARATLCA_COOKIE_SECURE", "on")
    assert auth.secure_cookie(_request("http")) is True
    monkeypatch.setenv("BHARATLCA_COOKIE_SECURE", "off")
    assert auth.secure_cookie(_request("https")) is False


# ---------------------------------------------------------------- api/hosted.py
def test_hosted_app_serves_the_api_under_api():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from api import hosted
    c = TestClient(hosted.app)
    assert c.get("/api/health").json() == {"status": "ok"}
    assert c.get("/").json() == {"status": "ok", "api": "/api"}
    assert c.get("/health").status_code == 404                      # nothing outside /api
    assert c.get("/api/openapi.json").status_code == 200            # interactive docs stay at /api/docs


def test_hosted_image_writes_only_to_tmp():
    """A-DEP-07: the image's user cannot write to /app, so every file the API writes is moved to /tmp."""
    image = (ROOT / "deploy" / "api" / "Dockerfile").read_text()
    env = dict(kv.split("=", 1) for line in image.splitlines() if line.startswith("ENV ")
               for kv in line.split()[1:])
    assert image.index("USER bharatlca") > image.index("COPY . .")             # /app stays root's
    for var in ("BHARATLCA_CONTRIB_DIR", "BHARATLCA_SIGNOFFS_FILE", "BHARATLCA_GAPS_DIR"):
        assert env[var].startswith("/tmp/"), var


def test_signoff_file_follows_the_setting(monkeypatch, tmp_path):
    """The Provenance sign-off appends to $BHARATLCA_SIGNOFFS_FILE when it is set (the hosted image), and creates it."""
    import importlib

    from ingestion import signoffs
    target = tmp_path / "copy" / "signoffs.csv"
    monkeypatch.setenv("BHARATLCA_SIGNOFFS_FILE", str(target))
    try:
        importlib.reload(signoffs)
        assert signoffs.FILE == target
        signoffs.record({"source_id": "s1", "reviewer": "a@example.org", "approved_at": "2026-12-11T00:00:00+00:00",
                         "values_approved": 3, "fingerprint": "f"})
        assert [r["source_id"] for r in signoffs.read()] == ["s1"]
        assert target.read_text().splitlines()[0] == ",".join(signoffs.FIELDS)
    finally:
        monkeypatch.delenv("BHARATLCA_SIGNOFFS_FILE")
        importlib.reload(signoffs)
    assert signoffs.FILE == ROOT / "data" / "signoffs.csv"                       # local default unchanged


# ---------------------------------------------------------------- scripts/neon_load.py
def test_neon_load_refuses_pooled_or_passwordless(monkeypatch, capsys):
    from scripts import neon_load
    monkeypatch.delenv("BHARATLCA_DB_POOLER", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert neon_load.run([]) == 2
    monkeypatch.setenv("DATABASE_URL", NEON_POOLED)
    monkeypatch.setenv("BHARATLCA_READER_PASSWORD", "x" * 32)
    assert neon_load.run([]) == 2 and "direct" in capsys.readouterr().err
    monkeypatch.setenv("DATABASE_URL", NEON_DIRECT)
    monkeypatch.delenv("BHARATLCA_READER_PASSWORD")
    assert neon_load.run([]) == 2 and "BHARATLCA_READER_PASSWORD" in capsys.readouterr().err
    monkeypatch.setenv("BHARATLCA_READER_PASSWORD", "short")
    assert neon_load.run([]) == 2


def test_neon_load_refuses_to_wipe_the_vault_without_reset(monkeypatch, capsys):
    """A database holding only confidential supplier entries (schema vault) is refused too: --reset drops it."""
    psycopg = pytest.importorskip("psycopg")
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    from ingestion import vault
    from scripts import neon_load
    base = os.environ.get("TEST_DATABASE_URL")
    if not base:
        pytest.skip("TEST_DATABASE_URL not set")
    name = f"bharatlca_neonload_{os.getpid()}"
    try:
        admin = psycopg.connect(base, autocommit=True, connect_timeout=5)
    except psycopg.OperationalError:
        pytest.skip("test database not reachable")
    with admin:
        try:
            admin.execute(f'CREATE DATABASE "{name}"')
        except psycopg.errors.InsufficientPrivilege:
            pytest.skip("the test login may not create databases")
        try:
            url = make_conninfo("", **{**conninfo_to_dict(base), "dbname": name})
            with psycopg.connect(url, autocommit=True) as c:
                vault.ensure(c)
                c.execute("""INSERT INTO vault.entry (contributor_hash, product, product_unit, metric, value, year)
                             VALUES ('h', 'steel', 'kg', 'gwp100_kg_co2e', 2.0, 2025)""")
            monkeypatch.delenv("BHARATLCA_DB_POOLER", raising=False)
            monkeypatch.setenv("DATABASE_URL", url)
            assert neon_load.run([]) == 3
            err = capsys.readouterr().err
            assert "1 confidential supplier entries" in err and "vault" in err and "--reset" in err
        finally:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def test_neon_load_prints_no_password():
    from scripts import neon_load
    assert neon_load.pooled_host("ep-calm-moon-123456.ap-southeast-1.aws.neon.tech") \
        == "ep-calm-moon-123456-pooler.ap-southeast-1.aws.neon.tech"
    assert neon_load.pooled_host("ep-calm-moon-123456-pooler.ap-southeast-1.aws.neon.tech") \
        == "ep-calm-moon-123456-pooler.ap-southeast-1.aws.neon.tech"
    assert neon_load.pooled_host("db") == "db"
    out = neon_load.masked("postgresql://owner:s3cret@ep-a.aws.neon.tech/neondb?sslmode=require&channel_binding=require",
                           user="bharatlca_reader", host="ep-a-pooler.aws.neon.tech")
    assert "s3cret" not in out
    assert out == ("postgresql://bharatlca_reader:<BHARATLCA_READER_PASSWORD>@ep-a-pooler.aws.neon.tech/neondb"
                   "?sslmode=require&channel_binding=require")


# ---------------------------------------------------------------- vercel.json
def test_vercel_config_routes_api_to_the_container_and_the_rest_to_the_spa():
    cfg = json.loads((ROOT / "vercel.json").read_text())
    web, api = cfg["services"]["web"], cfg["services"]["api"]
    assert "VITE_API_BASE=/api" in web["buildCommand"]
    assert web["rewrites"] == [{"source": "/(.*)", "destination": "/index.html"}]   # deep links: /db, /login, /docs
    assert api["root"] == "./" and api["runtime"] == "container"
    image = (ROOT / api["root"] / api["entrypoint"]).read_text()
    assert "api.hosted:app" in image and "${PORT:-8080}" in image                # Vercel sets PORT (docs/deploy.md)
    assert [r["destination"] for r in cfg["rewrites"]] == [{"service": "api"}, {"service": "web"}]
    assert cfg["rewrites"][0]["source"] == "/api/(.*)"


def test_served_api_reads_snapshots_and_tests_do_not():
    """A-DEP-09: every place that starts the API serves the committed snapshots and limits glibc arenas; the
    compose `environment` (also seen by `docker compose run api pytest` and ETL scripts) does not switch it on."""
    hosted = (ROOT / "deploy" / "api" / "Dockerfile").read_text()
    env = dict(kv.split("=", 1) for line in hosted.splitlines() if line.startswith("ENV ") for kv in line.split()[1:])
    assert env["BHARATLCA_SNAPSHOT_MODE"] == "serve" and env["MALLOC_ARENA_MAX"] == "2"
    offline_stage = (ROOT / "Dockerfile").read_text().split("AS offline", 1)[1]
    assert "BHARATLCA_SNAPSHOT_MODE=serve" in offline_stage and "MALLOC_ARENA_MAX=2" in offline_stage
    assert "BHARATLCA_SNAPSHOT_MODE: serve" in (ROOT / "docker-compose.offline.yml").read_text()
    compose = (ROOT / "docker-compose.yml").read_text()
    command = next(line for line in compose.splitlines() if line.strip().startswith("command:"))
    assert '"BHARATLCA_SNAPSHOT_MODE=serve"' in command and "uvicorn" in command
    assert "BHARATLCA_SNAPSHOT_MODE:" not in compose                 # not in the environment block
    assert 'MALLOC_ARENA_MAX: "2"' in compose
    assert 'setdefault("BHARATLCA_SNAPSHOT_MODE", "serve")' in (ROOT / "scripts" / "offline_start.py").read_text()
