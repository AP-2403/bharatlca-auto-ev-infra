"""Grid-layer store: the N1 Parquet tables in data/processed read through DuckDB (Round 1 PDF §6.2 stack table:
"Parquet/DuckDB for grid data").

Every *.parquet file in data/processed is a view with the file's stem as its name (grid_state_year, tod_profile,
charging_profile, grid_india_15min, cea_stations, ...), so the grid layer can be queried with SQL without loading it
into PostgreSQL. The engine reads its tables here (engine/scenario.py); grid contributions released through the
Contribute flow are appended there, after this read.

    python -m grid.store "SELECT state_code, ef_consumption FROM grid_state_year WHERE year = 2030 AND
                          scenario = 'planned' ORDER BY 2 DESC LIMIT 5"
"""
from __future__ import annotations

import re
import sys
import threading
from pathlib import Path

import duckdb
import pandas as pd

PROCESSED = Path(__file__).resolve().parents[1] / "data" / "processed"
_local = threading.local()


def tables(root: Path = PROCESSED) -> dict[str, Path]:
    return {p.stem: p for p in sorted(root.glob("*.parquet")) if re.fullmatch(r"[a-z0-9_]+", p.stem)}


def connect(root: Path = PROCESSED) -> duckdb.DuckDBPyConnection:
    """An in-memory DuckDB with one view per Parquet table (one connection per thread: the API is threaded)."""
    key = str(root)
    cons = getattr(_local, "cons", None)
    if cons is None:
        cons = _local.cons = {}
    if key not in cons:
        con = duckdb.connect(":memory:")
        for name, path in tables(root).items():
            con.execute(f"CREATE VIEW {name} AS SELECT * FROM read_parquet('{path.as_posix()}')")
        cons[key] = con
    return cons[key]


def query(sql: str, params: list | None = None, root: Path = PROCESSED) -> pd.DataFrame:
    return connect(root).execute(sql, params or []).df()


def table(name: str, root: Path = PROCESSED) -> pd.DataFrame:
    if name not in tables(root):
        raise FileNotFoundError(f"no grid table {name!r} in {root}")
    return query(f"SELECT * FROM {name}", root=root)


if __name__ == "__main__":
    print(query(sys.argv[1]).to_string() if len(sys.argv) > 1 else "\n".join(tables()))
