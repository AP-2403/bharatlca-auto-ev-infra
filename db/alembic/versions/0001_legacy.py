"""Verify the pre-Alembic schema before recording the baseline."""
from alembic import op
from sqlalchemy import text

revision = "0001_legacy"
down_revision = None


def upgrade():
    conn = op.get_bind()
    if not conn.scalar(text("SELECT to_regclass('public.schema_migrations') IS NOT NULL")):
        raise RuntimeError("Initialize the catalogue and run python -m db.migrate first.")
    expected = {"001_explorer.sql", "002_auth.sql", "003_settings.sql", "004_upgrade.sql",
                "005_reader_functions.sql"}
    applied = set(conn.scalars(text("SELECT filename FROM public.schema_migrations")))
    if not expected.issubset(applied):
        raise RuntimeError("Incomplete legacy migrations. Run python -m db.migrate first.")
    op.execute("REVOKE ALL ON public.alembic_version FROM PUBLIC, bharatlca_reader")


def downgrade():
    raise RuntimeError("The legacy baseline is retained. Only later revisions can be downgraded.")
