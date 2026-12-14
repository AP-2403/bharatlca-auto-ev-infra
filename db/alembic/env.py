"""Run online only. Existing databases are upgraded without resetting their data."""
from alembic import context
from sqlalchemy import text

from db.migrate import _LOCK_KEY


def run(connection):
    connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _LOCK_KEY})
    context.configure(connection=connection, version_table_schema="public")
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    raise RuntimeError("BharatLCA migrations require a PostgreSQL connection.")
if context.config.cmd_opts and getattr(context.config.cmd_opts, "autogenerate", False):
    raise RuntimeError("Use explicit revisions: ORM metadata covers only part of the catalogue.")

bound = context.config.attributes.get("connection")
if bound is not None:
    run(bound)
else:
    from db.orm import engine

    with engine.begin() as connection:
        run(connection)
