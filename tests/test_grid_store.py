"""grid/store.py: the grid Parquet tables read through DuckDB give the same data as pandas."""
import pandas as pd
import pytest

from grid import store


def test_views_match_parquet():
    t = store.tables()
    assert {"grid_state_year", "tod_profile", "charging_profile"} <= set(t)
    for name in ("grid_state_year", "tod_profile", "charging_profile"):
        a, b = store.table(name), pd.read_parquet(t[name])
        assert list(a.columns) == list(b.columns) and len(a) == len(b)
        for c in a.columns:
            if pd.api.types.is_numeric_dtype(b[c]):
                assert a[c].to_numpy(float) == pytest.approx(b[c].to_numpy(float), nan_ok=True)
            else:
                assert a[c].astype(str).tolist() == b[c].astype(str).tolist()


def test_sql_query():
    q = store.query("SELECT count(DISTINCT state_code) AS n FROM grid_state_year WHERE scenario = ?", ["planned"])
    assert int(q["n"][0]) >= 30
    with pytest.raises(FileNotFoundError):
        store.table("nope")
