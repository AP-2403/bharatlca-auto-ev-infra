"""ETL connector: ICCT working paper ID-424 'Evaluating India's end-of-life vehicle ecosystem' (2026), Figure 5.

Round 1 PDF §4.3: "end-of-life material split from an Indian end-of-life hatchback [5]" -> N7 default.
Figure 5 (p. 12): material composition of an average end-of-life hatchback passenger car in India,
713 kg (sources quoted: Sharma and Pandey 2020; Pawlowska 2012).

Assumptions register:
  A-EOL-01  The split describes vehicles reaching end of life now (built ~2005-2010) after fluid draining;
            it is the default for what an RVSF recovers (N7), NOT a bill of materials for a new car
            (plastic 4.9 % vs ~17 % in GREET's current car). New-car BOMs: ingestion/etl/greet_car.py.
  A-EOL-02  'Others' (9.1 %) = electronics, foam, textile, fasteners, wood, adhesives, paint: treated as
            residue to landfill / energy recovery unless N7 states otherwise.

Run:  python -m ingestion.etl.icct_eol
"""
from __future__ import annotations

import re
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PDF = ROOT / "data" / "raw" / "vehicles" / "ID-424-–-End-of-life-vehicles_working-paper_final-v2.pdf"
SHA256 = "3b3dc16e2e058a4e340dc6a850c4c821500e83a2441e25b8cfc32109ce85be32"
SOURCE_ID = "icct-eol-india-2026"
MATERIALS = ("Steel", "Aluminum", "Copper", "Lead", "Plastic", "Rubber", "Glass", "Fluids", "Others")


class EolFormatError(RuntimeError):
    pass


@cache
def read_split() -> dict:
    """{'mass_kg': 713, 'page': 12, 'shares': {material: fraction}} from Figure 5."""
    import pdfplumber

    with pdfplumber.open(PDF) as pdf:
        for i, page in enumerate(pdf.pages):
            text = page.extract_text() or ""
            if "Figure 5" in text and "end-of-life hatchback" in text:
                break
        else:
            raise EolFormatError("Figure 5 not found")
    lines = [ln.strip() for ln in text.splitlines()]
    shares = {}
    for m in MATERIALS:
        j = next(k for k, ln in enumerate(lines) if ln == m or ln.endswith(" " + m))
        pct = re.search(r"([\d.]+)%", " ".join(lines[j + 1:j + 3]))
        if not pct:
            raise EolFormatError(f"Figure 5: no share after {m!r}")
        shares[m.lower().replace("aluminum", "aluminium")] = float(pct.group(1)) / 100
    mass = re.search(r"(\d[\d,]*) kg", text)
    if not mass or abs(sum(shares.values()) - 1) > 0.002:
        raise EolFormatError(f"Figure 5: mass or shares (sum {sum(shares.values()):.3f}) not as expected")
    return {"mass_kg": float(mass.group(1).replace(",", "")), "page": i + 1, "shares": shares}


def main() -> int:
    from ingestion.etl.cea_baseline import sha256

    print(f"{PDF.name}: sha256 {'OK' if sha256(PDF) == SHA256 else 'CHANGED'}")
    s = read_split()
    print(f"end-of-life hatchback {s['mass_kg']:.0f} kg (p. {s['page']}): "
          + ", ".join(f"{k} {v:.1%}" for k, v in s["shares"].items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
