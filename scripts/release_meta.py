"""Release metadata committed with the code (data/release.json): version, git tag, data hash and the Zenodo DOI.

The API's /meta/release falls back to it when the database has no release (fresh clone, offline image) and fills the
DOI from it for the same version, so the About page shows the DOI everywhere.

    python -m scripts.release_meta set v1.0.0            version, date and data hash of the current data
    python -m scripts.release_meta doi 10.5281/zenodo.N  record the DOI Zenodo minted for that release
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "data" / "release.json"


def load() -> dict:
    return json.loads(FILE.read_text()) if FILE.exists() else {}


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in ("set", "doi"):
        print(__doc__)
        return 2
    d = load()
    if argv[0] == "set":
        from ingestion.contribute import data_hash
        d = {"version": argv[1], "git_tag": argv[1], "date": dt.date.today().isoformat(), "data_hash": data_hash(),
             "doi": None, "repository": "https://github.com/AP-2403/bharatlca-auto-ev-infra"}
    else:
        d["doi"] = argv[1]
    FILE.write_text(json.dumps(d, indent=1) + "\n")
    print(json.dumps(d, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
