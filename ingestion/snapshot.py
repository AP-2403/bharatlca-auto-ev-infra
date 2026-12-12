"""Snapshots of the ETL readers the running app uses, so a clean clone runs without data/raw.

data/raw is not in git (DVC; some sources are citation-only and may not be redistributed). The engine and API still
call a few ETL readers at run time (GREET battery and car tables, PPAC tables, end-of-life and IPCC checks). Each such
reader is decorated with @snapshot. Two modes, chosen by BHARATLCA_SNAPSHOT_MODE (read on every first call):

  refresh (default: tests, ETL scripts, CI, `docker compose run`)
    * raw file present  -> the reader runs as usual (hash and quoted-span checks included) and its result is written
                           to data/processed/snapshot/<module>.<function>[__args].json when it changed;
    * raw file missing  -> (OSError) the committed snapshot is returned instead.
  serve (the running API: docker-compose.yml, deploy/api/Dockerfile, the offline image)
    * snapshot present  -> it is returned and the reader is not run, even when the raw file is there;
    * snapshot missing  -> the reader runs as in refresh mode (and writes the snapshot).

Snapshots therefore only ever hold values that passed the connector's checks on a machine with the documents, and
`git diff data/processed/snapshot` shows any change a document update causes. Both modes return the value as read
back from the snapshot text (floats to 15 significant digits), so the same inputs give the same numbers whether the
API serves snapshots or a test reads the documents; a snapshot is written to a temporary file and then swapped in. Results are memoised per process, and
the memo is single-flight: when several threads ask for the same value at once, one computes it and the others wait.

Assumptions:
  A-DEP-09  The running API reads the committed snapshots and never re-reads the source documents at request time
            (BHARATLCA_SNAPSHOT_MODE=serve): reading the PPAC and IPCC PDFs took about 50 s and 1.5 GB on the first
            calculation after every start, and longer when several first requests arrived together. The snapshots
            are refreshed from the raw documents wherever the default refresh mode runs with data/raw present:
            the test suite, the ETL scripts and CI. A changed document therefore reaches the running API through
            a refreshed, reviewed snapshot in git and a restart, not by itself.
"""
from __future__ import annotations

import copy
import json
import os
import re
import threading
from functools import wraps
from pathlib import Path

import numpy as np
import pandas as pd

SNAP = Path(__file__).resolve().parents[1] / "data" / "processed" / "snapshot"
_MAX_KEY = 80


def _default(o):
    if isinstance(o, pd.DataFrame):
        return {"__df__": json.loads(o.to_json(orient="split", double_precision=15))}
    if isinstance(o, pd.Series):
        return {"__series__": json.loads(o.to_json(orient="split", double_precision=15))}
    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, tuple):
        return list(o)
    raise TypeError(f"cannot snapshot {type(o).__name__}")


def _hook(d: dict):
    if "__df__" in d:
        s = d["__df__"]
        return pd.DataFrame(s["data"], index=s["index"], columns=s["columns"])
    if "__series__" in d:
        s = d["__series__"]
        return pd.Series(s["data"], index=s["index"], name=s.get("name"))
    return d


def dumps(obj) -> str:
    return json.dumps(obj, default=_default, indent=1, sort_keys=True) + "\n"


def loads(text: str):
    return json.loads(text, object_hook=_hook)


def _key(fn, args, kwargs) -> str | None:
    base = f"{fn.__module__.rsplit('.', 1)[-1]}.{fn.__name__}"
    if not args and not kwargs:
        return base
    tail = ",".join([repr(a) for a in args] + [f"{k}={v!r}" for k, v in sorted(kwargs.items())])
    if len(tail) > _MAX_KEY:
        return None                       # called with data (e.g. pre-read pages): not snapshotted
    return base + "__" + re.sub(r"[^A-Za-z0-9._=-]+", "_", tail).strip("_")


MODE_ENV = "BHARATLCA_SNAPSHOT_MODE"


def serving() -> bool:
    """True when a committed snapshot is used without running the reader (A-DEP-09)."""
    return os.environ.get(MODE_ENV, "").strip().lower() == "serve"


def snapshot(fn):
    memo: dict[str, object] = {}
    locks: dict[str, threading.Lock] = {}
    guard = threading.Lock()

    def load(key: str, args, kwargs):
        path = SNAP / f"{key}.json"
        if serving() and path.exists():
            return loads(path.read_text())
        try:
            out = fn(*args, **kwargs)
        except OSError:                   # file missing (FileNotFoundError, or calamine's OSError)
            if not path.exists():
                raise
            return loads(path.read_text())
        text = dumps(out)
        if not path.exists() or path.read_text() != text:
            SNAP.mkdir(parents=True, exist_ok=True)
            # a reader (the running API) never sees a half-written file: write aside, then swap it in
            tmp = path.with_name(f"{path.name}.tmp{os.getpid()}-{threading.get_ident()}")
            try:
                tmp.write_text(text)
                os.replace(tmp, path)
            finally:
                tmp.unlink(missing_ok=True)
        return loads(text)                # the same numbers as serve mode, which reads this text back

    @wraps(fn)
    def wrapper(*args, **kwargs):
        key = _key(fn, args, kwargs)
        if key is None:
            return fn(*args, **kwargs)
        if key not in memo:
            with guard:
                lock = locks.setdefault(key, threading.Lock())
            with lock:                    # single flight: one thread loads, the others wait for its result
                if key not in memo:
                    memo[key] = load(key, args, kwargs)
        return copy.deepcopy(memo[key])

    wrapper.snapshot_key = lambda *a, **k: _key(fn, a, k)
    wrapper.snapshot_clear = memo.clear
    return wrapper
