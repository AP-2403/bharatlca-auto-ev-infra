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
