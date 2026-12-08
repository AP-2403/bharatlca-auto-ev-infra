"""Database connection helpers."""
from __future__ import annotations

import os
from pathlib import Path

import psycopg

DEFAULT_URL = "postgresql://bharatlca:bharatlca@localhost:5432/bharatlca"
SCHEMA = Path(__file__).resolve().parent / "schema.sql"


def url() -> str:
    return os.environ.get("DATABASE_URL", DEFAULT_URL)


def connect(autocommit: bool = True) -> psycopg.Connection:
    return psycopg.connect(url(), autocommit=autocommit)


def reset_schema(conn: psycopg.Connection) -> None:
    """Drop everything and apply db/schema.sql. Development and tests only."""
    with conn.cursor() as cur:
        cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public; DROP SCHEMA IF EXISTS vault CASCADE;")
        cur.execute(SCHEMA.read_text())
