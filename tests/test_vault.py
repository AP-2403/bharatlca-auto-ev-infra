"""N8 confidential supplier vault (ingestion/vault.py): aggregates of >= 5 contributors only, no dominant one."""
import os

import pytest

psycopg = pytest.importorskip("psycopg")

from db.connect import reset_schema
from ingestion import vault


@pytest.fixture
def conn(monkeypatch, tmp_path):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    try:
        c = psycopg.connect(url, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("test database not reachable")
    reset_schema(c)
    from db.seed.seed import seed_reference, seed_sources
    seed_sources(c)
    seed_reference(c)
    monkeypatch.setenv("BHARATLCA_CONTRIB_DIR", str(tmp_path))
    yield c
    c.close()


def _add(c, names, values, product="steel", metric="gwp100_kg_co2e", year=2025):
    for n, v in zip(names, values):
        vault.submit(c, n, product, "kg", metric, v, year)


def test_withheld_below_five_and_dominance(conn):
    _add(conn, ["A", "B", "C", "D"], [2.0, 2.2, 2.4, 2.6])
    a = vault.aggregates(conn)[0]
    assert a["n_contributors"] == 4 and not a["publishable"] and "mean" not in a
    _add(conn, ["E"], [50.0])                                   # 5th contributor, but dominant
    a = vault.aggregates(conn)[0]
    assert a["n_contributors"] == 5 and not a["publishable"] and "exceeds" in a["withheld"]
    with pytest.raises(vault.VaultError):
        vault.to_template(conn, a["key"])


def test_publish_mean_and_one_vote_per_company(conn):
    _add(conn, ["A", "B", "C", "D", "E"], [2.0, 2.0, 3.0, 3.0, 4.0])
    _add(conn, ["  a "], [4.0])                                  # same company (normalised name): averaged first
    a = vault.aggregates(conn)[0]
    assert a["publishable"] and a["n_contributors"] == 5
    assert a["mean"] == pytest.approx((3.0 + 2.0 + 3.0 + 3.0 + 4.0) / 5)
    assert not {"min", "max", "values"} & set(a)
    with conn.cursor() as cur:
        cur.execute("SELECT contributor_hash FROM vault.entry LIMIT 1")
        assert len(cur.fetchone()[0]) == 64                      # names are not stored


def test_aggregate_through_contribute(conn):
    from ingestion import contribute as ct
    _add(conn, list("ABCDEF"), [2.0, 2.1, 2.2, 2.3, 2.4, 2.5])
    key = vault.aggregates(conn)[0]["key"]
    t = vault.to_template(conn, key)
    p = t["processes"][0]
    assert p["exchanges"][0]["amount"] == pytest.approx(2.25) and p["gapfill_level"] in (1, 2)
    s = ct.submit(conn, "process", t, "ICAT data team")
    assert s["status"] == "checks_passed", s["checks"]


def test_rejects_bad_input(conn):
    for args in (("A", "nope-flow", "kg", "gwp100_kg_co2e", 1.0, 2025), ("A", "steel", "kg", "water", 1.0, 2025),
                 ("A", "steel", "kg", "gwp100_kg_co2e", -1.0, 2025), ("", "steel", "kg", "gwp100_kg_co2e", 1.0, 2025)):
        with pytest.raises(vault.VaultError):
            vault.submit(conn, *args)


def test_electricity_aggregate_uses_grid_factor(conn):
    from engine.battery import india_ef
    _add(conn, list("ABCDE"), [10.0, 11.0, 12.0, 13.0, 14.0], product="aluminium-primary-ingot", metric="electricity_kwh",
         year=2023)
    t = vault.to_template(conn, vault.aggregates(conn)[0]["key"])
    ex = t["processes"][0]["exchanges"][0]
    assert ex["amount"] == pytest.approx(12.0 * india_ef(2025, "historical"))
    assert "national grid 2025" in ex["provenance"]["quoted_span"]


def test_published_values_are_rounded(conn):
    # A-N8-05: an exact mean before and after one more supplier would give that supplier's value
    _add(conn, list("ABCDE"), [2.0123, 2.1456, 2.2789, 2.3012, 2.4345])
    a = vault.aggregates(conn)[0]
    assert a["mean"] == pytest.approx(2.23) and a["mean"] == float(f"{a['mean']:.3g}")
    assert a["cv"] == float(f"{a['cv']:.2g}")
