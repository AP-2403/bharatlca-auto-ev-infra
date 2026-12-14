"""Migration 004 (db/migrations/004_upgrade.sql) and the bookkeeping of db/migrate.py, on the CS-A catalogue in the
test database: help text, indexes, rules, change times, who may read review items, log retention, the vault table,
role limits, and that the index-backed search finds exactly what the one-pass search found (A-DB-04)."""
import os
import shutil

import pytest

psycopg = pytest.importorskip("psycopg")
from psycopg import sql

from api import dbexplorer as dx
from db import connect as dbc
from db import migrate
from validation import cs_a_production as csp

PUBLIC = ["audit_log", "bom", "bom_item", "cf", "exchange", "exchange_candidate", "flow", "grid_scenario",
          "impact_category", "process", "provenance", "release", "review_item", "source", "submission", "vehicle"]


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
    from ingestion.templates_loader import load_bom_template, load_process_template
    dbc.reset_schema(c)
    for t in csp.templates():
        load_process_template(c, t)
    seed_reference(c)
    seed_sources(c)
    for v in csp.vehicles():
        load_bom_template(c, v)
    migrate.apply(c)                                    # as neon_load does after the seed: statistics now
    yield c
    c.close()


def _reader():
    return dbc.reader_connect(os.environ["TEST_DATABASE_URL"], autocommit=True)


# ---------------------------------------------------------------- help text
def test_every_public_table_and_column_has_a_comment(owner):
    missing = owner.execute("""
        SELECT c.relname, a.attname FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid
        WHERE c.relnamespace = 'public'::regnamespace AND c.relname = ANY(%s) AND a.attnum > 0
          AND NOT a.attisdropped AND coalesce(col_description(c.oid, a.attnum), '') = ''""", (PUBLIC,)).fetchall()
    assert missing == []
    tables = owner.execute("""SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace
                              AND relname = ANY(%s) AND coalesce(obj_description(oid, 'pg_class'), '') <> ''""",
                           (PUBLIC,)).fetchall()
    assert sorted(t for (t,) in tables) == PUBLIC
    assert owner.execute("SELECT obj_description('auth.event'::regclass, 'pg_class')").fetchone()[0]


# ---------------------------------------------------------------- indexes
def test_every_link_has_an_index(owner):
    """Each foreign key's columns lead some index, so a record's links and referrers are index lookups."""
    unindexed = owner.execute("""
        SELECT conrelid::regclass::text, conname FROM pg_constraint f
        WHERE contype = 'f' AND connamespace IN ('public'::regnamespace, 'auth'::regnamespace)
          AND NOT EXISTS (SELECT 1 FROM pg_index i WHERE i.indrelid = f.conrelid
                          AND (i.indkey::int2[])[0:array_length(f.conkey, 1) - 1] = f.conkey)""").fetchall()
    assert unindexed == []


def test_index_names_follow_the_convention(owner):
    names = {n for (n,) in owner.execute("""SELECT indexname FROM pg_indexes
                                            WHERE schemaname IN ('public', 'auth')""").fetchall()}
    assert not names & {"process_dims", "exchange_process", "app_session_expires", "app_session_user",
                        "api_token_user", "event_at", "event_action"}
    assert {"process_state_year_route_idx", "audit_log_object_ids_idx", "event_at_id_idx",
            "exchange_candidate_selected_key", "bom_vehicle_id_version_key", "provenance_quoted_span_trgm"} <= names


def test_pg_trgm_lives_in_schema_extensions_and_the_reader_finds_it(owner):
    assert owner.execute("SELECT extnamespace::regnamespace::text FROM pg_extension WHERE extname = 'pg_trgm'"
                         ).fetchone()[0] == "extensions"
    with _reader() as r:
        assert r.execute("SELECT word_similarity('alumnium', 'Aluminium, primary') > 0.5").fetchone()[0]


def _old_search(conn, t: dict, cols: list[dict], words: list[str], q: str, fuzzy: bool) -> set:
    """The search before 004: every searched column unpivoted in one pass (no index can serve it)."""
    values = sql.SQL(", ").join(sql.SQL("({}, {}::text, {})").format(
        sql.Literal(c["name"]), sql.Identifier(c["name"]), sql.Literal(c["category"] == "text")) for c in cols)
    rowtext = sql.SQL("concat_ws(' ', {})").format(
        sql.SQL(", ").join(sql.SQL("{}::text").format(sql.Identifier(c["name"])) for c in cols))
    allwords = sql.SQL("({} ILIKE ALL(%(pats)s::text[]) AND v.val ILIKE ANY(%(pats)s::text[]))").format(rowtext)
    sim = sql.SQL("CASE WHEN v.fz THEN word_similarity(%(q)s::text, v.val) ELSE 0 END" if fuzzy else "0")
    pk = sql.SQL(", ").join(sql.Identifier(c) for c in t["primary_key"])
    query = sql.SQL("""SELECT v.col, round((CASE WHEN v.val ILIKE %(pat)s THEN 1.0 WHEN {a} THEN 0.9 ELSE {s} END)::numeric, 6), {pk}
                       FROM {t} CROSS JOIN LATERAL (VALUES {values}) AS v(col, val, fz)
                       WHERE v.val IS NOT NULL AND (v.val ILIKE %(pat)s OR {a} OR {s} >= %(min)s)""").format(
        a=allwords, s=sim, pk=pk, t=sql.Identifier(t["name"]), values=values)
    return set(conn.execute(query, _args(q, words)).fetchall())


def _args(q: str, words: list[str]) -> dict:
    return {"q": q, "pat": dx._like(q), "pats": [dx._like(w) for w in words], "words": words,
            "min": dx.SEARCH_MIN_SIMILARITY, "cap": 100_000}


@pytest.mark.parametrize("q", ["Bayer", "primary aluminium", "alumnium", "steel", "Steel BF", "100%", "kg", "cast"])
def test_index_backed_search_finds_exactly_what_the_one_pass_search_found(owner, q):
    with _reader() as r, r.transaction():
        r.execute("SELECT set_config('pg_trgm.word_similarity_threshold', %s, true)",
                  (str(dx.SEARCH_MIN_SIMILARITY - 0.01),))
        cat = dx._load_catalog(r)
        words = q.split()
        fuzzy = len(q) >= dx.SEARCH_FUZZY_MIN_CHARS
        for name, t in cat.items():
            linked = {c for fk in t["foreign_keys"] for c in fk["columns"]} - set(t["primary_key"])
            cols = [c for c in t["columns"] if c["category"] in ("text", "json") and c["name"] not in linked]
            if not cols or not t["primary_key"]:
                continue
            new = dx._search_query(t, cols, words, fuzzy)
            got = {(col, round(float(score), 6), *pk) for _l, col, _s, score, *pk in r.execute(new, _args(q, words))}
            assert got == {(c, float(s), *pk) for c, s, *pk in _old_search(r, t, cols, words, q, fuzzy)}, (q, name)


def test_the_trigram_index_can_serve_the_search(owner):
    """With sequential scans priced out, the planner reads the name column through its trigram index."""
    with _reader() as r, r.transaction():
        r.execute("SET LOCAL enable_seqscan = off")
        t = dx._load_catalog(r)["process"]
        cols = [c for c in t["columns"] if c["name"] == "name"]
        query = dx._search_query(t, cols, ["aluminium"], True)
        plan = "\n".join(x for (x,) in r.execute(sql.SQL("EXPLAIN ") + query, _args("aluminium", ["aluminium"])))
    assert "process_name_trgm" in plan


def test_statistics_are_fresh_after_a_migration(owner):
    assert owner.execute("SELECT reltuples FROM pg_class WHERE oid = 'public.process'::regclass").fetchone()[0] > 0


# ---------------------------------------------------------------- who may read what
def test_the_reader_gets_only_the_listed_tables(owner):
    with _reader() as r:
        for tname in PUBLIC:
            r.execute(sql.SQL("SELECT 1 FROM {} LIMIT 1").format(sql.Identifier(tname)))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            r.execute("SELECT * FROM schema_migrations")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            r.execute("SELECT * FROM vault.entry")
    assert owner.execute("SELECT to_regclass('vault.entry') IS NOT NULL").fetchone()[0]     # made by 004


def test_review_items_and_their_log_are_hidden_until_approved(owner):
    src = owner.execute("SELECT id FROM source ORDER BY id LIMIT 1").fetchone()[0]
    rid = owner.execute("""INSERT INTO review_item (source_id, doc_sha256, extracted, check_results)
                           VALUES (%s, 'abc', '{"value": "secret-pending-value"}', '[]') RETURNING id""",
                        (src,)).fetchone()[0]
    owner.execute("""INSERT INTO audit_log (actor, action, object_type, object_id, after)
                     VALUES ('n3', 'n3_queued', 'review_item', %s, '{"v": "secret-pending-value"}')""", (str(rid),))
    try:
        def seen() -> tuple[int, int]:
            with _reader() as r:
                return (r.execute("SELECT count(*) FROM review_item WHERE id = %s", (rid,)).fetchone()[0],
                        r.execute("SELECT count(*) FROM audit_log WHERE object_type = 'review_item' AND object_id = %s",
                                  (str(rid),)).fetchone()[0])
        assert seen() == (0, 0)
        for status in ("rejected", "re_extract"):
            owner.execute("UPDATE review_item SET status = %s, reviewer = 'R', decided_at = now() WHERE id = %s",
                          (status, rid))
            assert seen() == (0, 0), status
        owner.execute("UPDATE review_item SET status = 'approved' WHERE id = %s", (rid,))
        assert seen() == (1, 1)
    finally:
        owner.execute("DELETE FROM audit_log WHERE object_type = 'review_item' AND object_id = %s", (str(rid),))
        owner.execute("DELETE FROM review_item WHERE id = %s", (rid,))


# ---------------------------------------------------------------- change times and rules
def test_submissions_get_their_decision_and_change_times(owner):
    sid, _created, updated = owner.execute("""INSERT INTO submission (submitter, template_kind, payload)
                                             VALUES ('S', 'process', '{}') RETURNING id, created_at, updated_at"""
                                          ).fetchone()
    try:
        assert owner.execute("SELECT decided_at FROM submission WHERE id = %s", (sid,)).fetchone()[0] is None
        owner.execute("UPDATE submission SET status = 'checks_passed' WHERE id = %s", (sid,))
        d, u = owner.execute("SELECT decided_at, updated_at FROM submission WHERE id = %s", (sid,)).fetchone()
        assert d is None and u >= updated
        owner.execute("UPDATE submission SET status = 'approved', reviewer = 'R' WHERE id = %s", (sid,))
        d1 = owner.execute("SELECT decided_at FROM submission WHERE id = %s", (sid,)).fetchone()[0]
        assert d1 is not None
        owner.execute("UPDATE submission SET status = 'released' WHERE id = %s", (sid,))
        assert owner.execute("SELECT decided_at FROM submission WHERE id = %s", (sid,)).fetchone()[0] == d1
        owner.execute("UPDATE submission SET decided_at = NULL WHERE id = %s", (sid,))
        assert owner.execute("SELECT decided_at FROM submission WHERE id = %s", (sid,)).fetchone()[0] is not None
        with owner.transaction(force_rollback=True), pytest.raises(psycopg.errors.CheckViolation):
            owner.execute("ALTER TABLE submission DISABLE TRIGGER submission_stamp")
            owner.execute("UPDATE submission SET decided_at = NULL WHERE id = %s", (sid,))
    finally:
        owner.execute("DELETE FROM submission WHERE id = %s", (sid,))


def test_rules_are_validated_and_match_the_code_that_checks_contributions(owner):
    from integration.units import REFERENCE_UNITS
    from scripts.check_sources import ALLOWED
    rules = dict(owner.execute("""SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint
                                  WHERE contype = 'c' AND convalidated
                                    AND connamespace IN ('public'::regnamespace, 'auth'::regnamespace)""").fetchall())
    for name in ("source_licence_check", "source_url_check", "flow_unit_check", "process_year_check",
                 "process_state_code_check", "vehicle_battery_check", "provenance_approval_check", "submission_decided_check",
                 "app_user_email_check", "saved_query_sql_check"):
        assert name in rules, name                                   # added and validated on today's data
    assert all(f"'{lic}'" in rules["source_licence_check"] for lic in ALLOWED)
    assert rules["source_licence_check"].count("'") == 2 * len(ALLOWED)
    assert all(f"'{u}'" in rules["flow_unit_check"] for u in REFERENCE_UNITS)
    assert str(dx.QUERY_MAX_CHARS) in rules["saved_query_sql_check"]


@pytest.mark.parametrize("stmt", [
    "UPDATE process SET year = 1900 WHERE id = (SELECT min(id) FROM process)",
    "UPDATE process SET state_code = 'Maharashtra' WHERE id = (SELECT min(id) FROM process)",
    "UPDATE flow SET unit = 'banana' WHERE id = (SELECT min(id) FROM flow)",
    "UPDATE source SET licence = 'proprietary' WHERE id = (SELECT min(id) FROM source)",
    "UPDATE source SET url = 'ftp://example.org/x' WHERE id = (SELECT min(id) FROM source)",
    ("UPDATE provenance SET approved_at = CASE WHEN approved_at IS NULL THEN now() END "     # approver unchanged
     "WHERE id = (SELECT min(id) FROM provenance)"),
    """INSERT INTO vehicle (id, name, segment, powertrain, kerb_mass_kg, lab_energy, lab_energy_unit)
       VALUES ('zz-bev', 'No battery', 'compact-car', 'BEV', 1200, 0.15, 'kWh/km')""",
    "UPDATE exchange SET gsd = 0.5 WHERE id = (SELECT min(id) FROM exchange)",
])
def test_rules_refuse_bad_values(owner, stmt):
    with pytest.raises(psycopg.errors.CheckViolation):
        owner.execute(stmt)


def test_one_selected_candidate_and_one_bom_per_vehicle_version(owner):
    _bom, vehicle = owner.execute("SELECT id, vehicle_id FROM bom ORDER BY id LIMIT 1").fetchone()
    with pytest.raises(psycopg.errors.UniqueViolation):
        owner.execute("INSERT INTO bom (id, vehicle_id) VALUES ('zz-dup-bom', %s)", (vehicle,))
    ex, prov = owner.execute("SELECT id, provenance_id FROM exchange ORDER BY id LIMIT 1").fetchone()
    with owner.transaction(force_rollback=True):
        owner.execute("""INSERT INTO exchange_candidate (exchange_id, provenance_id, amount, dqi_mean, selected)
                         VALUES (%s, %s, 1, 2, true), (%s, %s, 2, 2, false)""", (ex, prov, ex, prov))
        with pytest.raises(psycopg.errors.UniqueViolation), owner.transaction():
            owner.execute("""INSERT INTO exchange_candidate (exchange_id, provenance_id, amount, dqi_mean, selected)
                             VALUES (%s, %s, 3, 2, true)""", (ex, prov))


# ---------------------------------------------------------------- retention of the sign-in log
def test_old_sign_in_events_go_when_a_session_starts(owner):
    owner.execute("""INSERT INTO auth.event (at, action) VALUES
                     (now() - interval '200 days', 'zz.old'), (now() - interval '100 days', 'zz.recent')""")
    token = os.urandom(32)
    try:
        owner.execute("INSERT INTO auth.app_session (token_hash, role, expires_at) VALUES (%s, 'guest', now() + "
                      "interval '1 hour')", (token,))
        left = {a for (a,) in owner.execute("SELECT action FROM auth.event WHERE action LIKE 'zz.%'").fetchall()}
        assert left == {"zz.recent"}
        owner.execute("UPDATE auth.app_session SET expires_at = now() - interval '1 second' WHERE token_hash = %s",
                      (token,))
        sessions, events = owner.execute("SELECT * FROM auth.prune_old_rows(90)").fetchone()
        assert sessions >= 1 and events == 1                      # the 100-day event, with a 90-day limit
    finally:
        owner.execute("DELETE FROM auth.event WHERE action LIKE 'zz.%'")
        owner.execute("DELETE FROM auth.app_session WHERE token_hash = %s", (token,))


# ---------------------------------------------------------------- db/migrate.py bookkeeping and role limits
def test_applied_files_are_recorded_skipped_and_rerun_when_changed(owner, tmp_path, monkeypatch):
    shutil.copy(migrate.MIGRATIONS / "003_settings.sql", tmp_path / "003_settings.sql")
    monkeypatch.setattr(migrate, "MIGRATIONS", tmp_path)
    try:
        assert migrate.apply_files(owner) == [("003_settings.sql", "current")]
        (tmp_path / "003_settings.sql").write_text((tmp_path / "003_settings.sql").read_text() + "\n-- edited\n")
        assert migrate.apply_files(owner) == [("003_settings.sql", "changed")]
        assert migrate.apply_files(owner) == [("003_settings.sql", "current")]
        (tmp_path / "999_zz.sql").write_text(migrate.NO_TRANSACTION + "\nSELECT 1;\n")
        with psycopg.connect(os.environ["TEST_DATABASE_URL"]) as c, pytest.raises(migrate.MigrationError):
            migrate.apply_files(c)                                 # inside a transaction: refused
        assert migrate.apply_files(owner)[-1] == ("999_zz.sql", "applied")
    finally:
        owner.execute("DELETE FROM schema_migrations WHERE filename = '999_zz.sql'")
        monkeypatch.undo()
        assert dict(migrate.apply_files(owner))["003_settings.sql"] == "changed"     # the real file again


def test_logins_have_their_limits(owner):
    def conf(role: str) -> dict:
        row = owner.execute("SELECT rolconfig FROM pg_roles WHERE rolname = %s", (role,)).fetchone()[0] or []
        return dict(x.split("=", 1) for x in row)
    me = owner.execute("SELECT current_user").fetchone()[0]
    assert {k: conf(me).get(k) for k in migrate.APP_SETTINGS} == migrate.APP_SETTINGS
    assert conf(dbc.READER_ROLE)["search_path"] == "public, extensions"
    assert conf(dbc.READER_ROLE)["statement_timeout"] == "5s"


def test_alembic_upgrade_preserves_existing_data_and_is_repeatable(owner):
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config()
    cfg.set_main_option("script_location", str(migrate.MIGRATIONS.parent / "alembic"))
    head = ScriptDirectory.from_config(cfg).get_current_head()
    with owner.transaction(force_rollback=True):
        owner.execute("INSERT INTO auth.event (action) VALUES ('test.alembic')")
        for _ in range(2):
            migrate.upgrade_revisions(owner)
            assert owner.execute("SELECT version_num FROM public.alembic_version").fetchall() == [(head,)]
            assert owner.execute("SELECT count(*) FROM auth.event WHERE action = 'test.alembic'").fetchone() == (1,)
