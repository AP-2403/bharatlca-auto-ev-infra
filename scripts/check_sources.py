"""CI guard for the source register (PDF §5 'Licensing': no licensed database is redistributed).

Fails if a source uses a forbidden licence, has an invalid tier, or a duplicate id.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

REGISTER = Path(__file__).resolve().parent.parent / "data" / "sources.csv"

ALLOWED = {
    "public-gov-publication", "GODL-India", "public-disclosure", "citation-only",
    "CC-BY-4.0", "CC-BY-SA-4.0", "CC0", "GREET-public", "EF-public", "to-verify",
}
FORBIDDEN_WORDS = ("ecoinvent", "gabi", "sphera", "proprietary")


def main() -> int:
    errors = []
    seen = set()
    with REGISTER.open() as fh:
        for i, row in enumerate(csv.DictReader(fh), start=2):
            sid = row["id"]
            if sid in seen:
                errors.append(f"line {i}: duplicate id {sid}")
            seen.add(sid)
            if row["tier"] not in {"1", "2", "3"}:
                errors.append(f"line {i} {sid}: tier must be 1, 2 or 3")
            lic = row["licence"]
            if lic not in ALLOWED or any(w in lic.lower() for w in FORBIDDEN_WORDS):
                errors.append(f"line {i} {sid}: licence {lic!r} not allowed")
    for e in errors:
        print("ERROR", e)
    print(f"{len(seen)} sources checked, {len(errors)} errors")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
