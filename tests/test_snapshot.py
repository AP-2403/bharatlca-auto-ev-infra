"""ingestion/snapshot.py: live result written, committed snapshot returned when the raw file is missing."""
import pandas as pd

from ingestion import snapshot as snap


def test_write_then_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(snap, "SNAP", tmp_path)
    state = {"raw": True}

    def table(kind: str):
        if not state["raw"]:
            raise FileNotFoundError("data/raw/x.pdf")
        return {"df": pd.DataFrame({"fy": ["2025-26"], "v": [0.123456789012345]}, index=[3]), "k": 1.5, "kind": kind}

    live = snap.snapshot(table)("a")
    assert (tmp_path / "test_snapshot.table__a.json").exists()
    state["raw"] = False
    got = snap.snapshot(table)("a")                  # fresh wrapper: no memo, raw missing -> snapshot
    pd.testing.assert_frame_equal(got["df"], live["df"])
    assert got["k"] == 1.5 and got["kind"] == "a"
    try:
        snap.snapshot(table)("b")                    # no snapshot for these args -> the original error
    except FileNotFoundError:
        pass
    else:
        raise AssertionError("expected FileNotFoundError")


def test_committed_snapshots_load():
    files = sorted(snap.SNAP.glob("*.json"))
    for f in files:
        snap.loads(f.read_text())


def _counting_reader(calls: list, delay: float = 0.0):
    import time

    def table(kind: str):
        calls.append(kind)
        time.sleep(delay)
        return {"kind": kind, "v": 1.25}
    return table


def test_serve_mode_uses_the_snapshot_without_running_the_reader(tmp_path, monkeypatch):
    """A-DEP-09: with BHARATLCA_SNAPSHOT_MODE=serve a committed snapshot is returned even when the raw file is there."""
    monkeypatch.setattr(snap, "SNAP", tmp_path)
    calls: list = []
    snap.snapshot(_counting_reader(calls))("a")                        # refresh (default): writes the snapshot
    assert calls == ["a"]
    monkeypatch.setenv(snap.MODE_ENV, "serve")
    assert snap.snapshot(_counting_reader(calls))("a") == {"kind": "a", "v": 1.25}
    assert calls == ["a"]                                               # the reader did not run
    snap.snapshot(_counting_reader(calls))("b")                         # no snapshot for "b": the reader runs
    assert calls == ["a", "b"] and (tmp_path / "test_snapshot.table__b.json").exists()


def test_default_mode_still_runs_the_reader(tmp_path, monkeypatch):
    monkeypatch.setattr(snap, "SNAP", tmp_path)
    monkeypatch.delenv(snap.MODE_ENV, raising=False)
    calls: list = []
    snap.snapshot(_counting_reader(calls))("a")
    snap.snapshot(_counting_reader(calls))("a")                         # fresh wrapper, snapshot exists: runs again
    assert calls == ["a", "a"]
    monkeypatch.setenv(snap.MODE_ENV, "refresh")
    snap.snapshot(_counting_reader(calls))("a")
    assert calls == ["a", "a", "a"]


def test_concurrent_first_calls_run_the_reader_once(tmp_path, monkeypatch):
    """Single flight, in both modes: eight threads asking at once share one run of the reader."""
    from concurrent.futures import ThreadPoolExecutor
    monkeypatch.setattr(snap, "SNAP", tmp_path)
    for mode in ("refresh", "serve"):
        monkeypatch.setenv(snap.MODE_ENV, mode)
        for f in tmp_path.glob("*.json"):
            f.unlink()                                                  # no snapshot: serve mode runs the reader too
        calls: list = []
        reader = snap.snapshot(_counting_reader(calls, delay=0.2))
        with ThreadPoolExecutor(8) as ex:
            got = list(ex.map(reader, ["a"] * 8))
        assert calls == ["a"], mode
        assert all(g == {"kind": "a", "v": 1.25} for g in got)
        got[0]["v"] = 0                                                 # each caller gets its own copy
        assert reader("a")["v"] == 1.25


def test_both_modes_give_the_same_numbers_and_no_file_is_left_half_written(tmp_path, monkeypatch):
    """B-03, B-04: a value that needs 16-17 digits comes back the same from the reader and from the snapshot, and the
    snapshot is swapped in whole (no temporary file stays behind)."""
    monkeypatch.setattr(snap, "SNAP", tmp_path)
    exact = 33198 / (33198 + 27784)

    def table(kind: str):
        return {"df": pd.DataFrame({"share": [exact]}, index=[2024])}
    monkeypatch.setenv(snap.MODE_ENV, "refresh")
    fresh = snap.snapshot(table)("a")["df"]
    monkeypatch.setenv(snap.MODE_ENV, "serve")
    served = snap.snapshot(table)("a")["df"]
    pd.testing.assert_frame_equal(fresh, served)
    assert fresh["share"].iloc[0] == served["share"].iloc[0]
    assert [f.name for f in tmp_path.iterdir()] == ["test_snapshot.table__a.json"]
