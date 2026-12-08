"""Snapshots of the ETL readers the running app uses, so a clean clone runs without data/raw.

data/raw is not in git (DVC; some sources are citation-only and may not be redistributed). The engine and API still
call a few ETL readers at run time (GREET battery and car tables, PPAC tables, end-of-life and IPCC checks). Each such
reader is decorated with @snapshot:

  * raw file present  -> the reader runs as usual (hash and quoted-span checks included) and its result is written to
                         data/processed/snapshot/<module>.<function>[__args].json when it changed;
  * raw file missing  -> (OSError) the committed snapshot is returned instead.

Snapshots therefore only ever hold values that passed the connector's checks on a machine with the documents, and
`git diff data/processed/snapshot` shows any change a document update causes. Results are memoised per process.
"""
from __future__ import annotations

import copy
import json
import re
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


def snapshot(fn):
    memo: dict[str, object] = {}

    @wraps(fn)
    def wrapper(*args, **kwargs):
        key = _key(fn, args, kwargs)
        if key is None:
            return fn(*args, **kwargs)
        if key not in memo:
            path = SNAP / f"{key}.json"
            try:
                out = fn(*args, **kwargs)
            except OSError:                   # file missing (FileNotFoundError, or calamine's OSError)
                if not path.exists():
                    raise
                out = loads(path.read_text())
            else:
                text = dumps(out)
                if not path.exists() or path.read_text() != text:
                    SNAP.mkdir(parents=True, exist_ok=True)
                    path.write_text(text)
            memo[key] = out
        return copy.deepcopy(memo[key])

    wrapper.snapshot_key = lambda *a, **k: _key(fn, a, k)
    return wrapper
