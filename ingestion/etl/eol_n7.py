"""N7 Indian end of life, basic version (Round 1 PDF §2 N7: "Reuse, recycling, energy recovery and disposal; formal vs.
informal share; ELV and battery EPR minimums as defaults; cut-off vs. Circular Footprint Formula toggle").

Inputs read here, each checked against its source text:
  epr_steel_target(fy)   ELV Rules 2025 steel-recovery EPR minimum for the target financial year: 8 % FY 2025-26 to
                         2029-30, 13 % FY 2030-31 to 2034-35, 18 % from FY 2035-36 (ICCT ID-424 p. 14, Figure 7)
  recyclability()        ~95 % recyclability of ELVs (ICCT ID-424 p. 13)
  disposal_kwh()         GREET2 Vehi_ADR 'Vehicle Disposal' (dismantling and shredding): electricity per vehicle
  ev_battery_collection  Battery Waste Management Rules 2022 (MoEFCC S.O. 3984(E)), Schedule II (xii): 70 %
  ev_recovery_target     rule 10(4) Table; ev_recycled_content: rule 4(14) Table (reported, A-N7-07/08)

Assumptions register (N7):
  A-N7-01  Formal share: the share of end-of-life cars handled by RVSFs equals the steel EPR minimum in force in the
           end-of-life year (PDF: "EPR minimums as defaults"). The rest goes to the informal sector. (2025: 1.88 lakh
           certificates of deposit against ~23 million ELVs in stock, ICCT p. 14-15, so the actual formal share is
           lower than any target today.)
  A-N7-02  Formal processing energy = GREET's vehicle disposal electricity per vehicle (not scaled by mass, as
           A-M-21), on the Indian base-year national grid x life-cycle multiplier (A-B-04; PDF §4.3: only the
           use-phase grid is time-explicit), the planned scenario's 2025 value, not sampled (A-G-06). Informal
           dismantling is manual: no processing energy is counted (open burning of cables and tyres is a known
           practice but unquantified here: a data gap).
  A-N7-03  Formal recovery of metals = ELV recyclability (95 %, ICCT). Non-metal residue (plastics, rubber, glass,
           others: automotive shredder residue) goes to landfill with no fossil GHG; energy recovery of ASR in cement
           kilns is not modelled yet (a data gap: it would add fossil CO2 to the first life under cut-off).
  A-N7-04  Informal metal recovery: PROVISIONAL, equal to the formal 95 %. Sharma & Pandey (2020) 'Recovery of resources
           from end-of-life passenger cars in the informal sector in India' would quantify it but is paywalled (not
           accessible to the team). Affects the CFF option only, not the cut-off default. GIZ / Chintan (2012)
           'The Story of a Dying Car in India' (Tables 2-3) supports the direction: every metal part is sold to
           kabaris and recyclers; the losses are non-metals (foam, filter paper, rubber burned or dumped; asbestos
           dumped), fluids (oil re-refined informally or burned) and A/C gas, "released into the air".
  A-N7-09  Mobile A/C refrigerant (HFC-134a) use-phase leakage and end-of-life venting: counted from IPCC 2006
           Vol. 3 Ch. 7, ingestion/etl/ipcc_mac.py (A-N7-10..14). Still not counted (data gap): burning of waste
           oil, foam and rubber in the informal sector.
  A-N7-05  Traction battery (BEV): the share collected and recycled = the BWMR 2022 EPR minimum for four-wheeler EV
           batteries, 70 % (Schedule II (xii): annual collection of at least 70 % of the quantity placed on the market
           8 years earlier, from FY 2029-30, and 100 % recycling or refurbishment of what is collected), independent
           of whether the car itself goes to an RVSF (the producer's obligation). Recycling route as CS-B
           (hydrometallurgical, engine/battery.py). Strong-hybrid packs (< 1 kWh) and 12 V lead-acid batteries: cut
           off (< 1 % of mass).
  A-N7-07  Four-wheeler collection is 70 % in every year: the principal rules list 80 % for FY 2039-40 (row (xi)),
           corrected to 70 % by the Battery Waste Management (Amendment) Rules 2023, S.O. 4669(E) of 25.10.2023,
           clause 11(c) (checked). Later amendments do not touch the EV targets: G.S.R. 190(E) 14.03.2024
           (environmental compensation, certificate prices; not loaded), S.O. 2374(E) 20.06.2024 (rule 4(14) table
           re-substituted with the same EV values, checked), S.O. 5210(E) 03.12.2024 (rule 13 penalties).
           Rule 10(4) material-recovery minimums for EV batteries (70 / 80 / 90 % of dry weight, 90 % from
           2026-27) count every material incl. casings; GREET's hydrometallurgical yields cover the cell active
           materials only, so they are not compared directly (pack casing metals are credited with the car).
  A-N7-08  Rule 4(14) recycled-content minimums for EV batteries (5 % 2027-28 rising to 20 % from 2030-31, of dry
           weight) are the default battery recycled share in production (engine/recycled.py, A-N7-15..19).
  A-N7-06  CFF credits (option): steel and cast iron recovered displace BF-BOF crude steel and are remelted by scrap
           EAF; aluminium displaces primary and is remelted as secondary ingot; A = 0.2 and Qs/Qp = 1 (as A-B-11).
           Copper and stainless steel have no Indian secondary route in the catalogue: not credited (a data gap).
           Recycled content at production (CFF R1) stays as in the catalogue's material routes.
"""
from __future__ import annotations

import re
from functools import cache
from pathlib import Path

from ingestion.etl import greet
from ingestion.etl.greet import G2, GreetFormatError, _sheet
from ingestion.snapshot import snapshot

EPR_STEEL = ((2025, 0.08), (2030, 0.13), (2035, 0.18))            # (first FY start year, minimum), ICCT p. 14
SOURCE_ID = "icct-eol-india-2026"
BWMR = Path(__file__).resolve().parents[2] / "data" / "raw" / "eol" / "battery-waste-management-rules-2022.pdf"
BWMR_SHA256 = "a3bbaca580f49f61997989284172f9de732d62d9a0bcf4397317d4657a25e300"
BWMR_SOURCE = "moefcc-bwmr-2022"
AMEND_2023 = BWMR.with_name("AmendBatteryWaste2023.pdf")
AMEND_2023_SHA256 = "838b8d53f4342aab069194658e01a309e6a51664d64e95108c288f0dcd83294e"
AMEND_2024B = BWMR.with_name("Final_SO2374_Battery_Waste_Management_Rules_20June24.pdf")
AMEND_2024B_SHA256 = "2d4089926c0008339abc4b9cd800a2df97e831e858b4468b81939b1d5e202219"
EV4W_COLLECTION, EV4W_FROM = 0.70, 2029                               # Schedule II (xii), A-N7-05
EV_RECOVERY = ((2024, 0.70), (2025, 0.80), (2026, 0.90))            # rule 10(4) Table, Electric Vehicle
EV_RECYCLED_CONTENT = ((2027, 0.05), (2028, 0.10), (2029, 0.15), (2030, 0.20))   # rule 4(14) Table


class N7FormatError(RuntimeError):
    pass


@cache
def _icct_text() -> str:
    import pdfplumber

    from ingestion.etl import icct_eol
    with pdfplumber.open(icct_eol.PDF) as pdf:
        return " ".join((p.extract_text() or "") for p in pdf.pages[11:15])     # pp. 12-15


@snapshot
@cache
def check_icct() -> dict:
    """Verify the quoted spans of ICCT ID-424 that the defaults rest on."""
    t = re.sub(r"\s+", " ", _icct_text())
    spans = {
        "epr": "the target for steel recovery starts at 8% for FY 2025–2026 to 2029–2030, increases to 13% for FY "
               "2030–2031 to FY 2034–2035, and reaches 18% from FY 2035–2036 onward",
        "recyclability": "high recyclability rates of around 95%",
    }
    for k, s in spans.items():
        if s not in t:
            raise N7FormatError(f"ICCT ID-424: quoted span for {k!r} not found")
    return {k: {"source_id": SOURCE_ID, "quoted_span": s} for k, s in spans.items()}


@snapshot
@cache
def check_bwmr() -> dict:
    """Verify the Battery Waste Management Rules 2022 (S.O. 3984(E), 22.08.2022) spans the N7 battery defaults use."""
    import hashlib

    import pdfplumber
    if hashlib.sha256(BWMR.read_bytes()).hexdigest() != BWMR_SHA256:
        raise N7FormatError(f"{BWMR.name}: sha256 changed")
    with pdfplumber.open(BWMR) as pdf:
        t = re.sub(r"\s+", " ", " ".join((p.extract_text() or "") for p in pdf.pages))
    spans = {
        "four_wheeler": "(xii) For Electric Vehicles (EV) Battery comprising of four wheelers:",
        "collection": "(v) 2033-2034 Minimum 70% of the quantity of Battery placed in the market in 2025-26.",
        "recycling": "100% recycling and/or refurbishment target of Extended Producer Responsibility collection target",
        "recovery": "4. Electric Vehicle 70 80 90",
        "recycled_content": "2. Electric Vehicle 5 10 15 20",
    }
    for k, sp in spans.items():
        if sp not in t:
            raise N7FormatError(f"BWMR 2022: quoted span for {k!r} not found")
    out = {k: {"source_id": BWMR_SOURCE, "quoted_span": sp} for k, sp in spans.items()}
    for path, sha, sid, k, sp in (
            (AMEND_2023, AMEND_2023_SHA256, "moefcc-bwmr-amend-2023", "row_xi_80_to_70",
             ("(c) in clause (xii), in the table, against Sl.No. (xi), in column (4), in the entries, for the "
              "figures \u201c80%\u201d, the figures \u201c70%\u201d shall be substituted.")),
            (AMEND_2024B, AMEND_2024B_SHA256, "moefcc-bwmr-amend-2024-2", "recycled_content_2024",
             "2. Electric Vehicle 5 10 15 20")):
        if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            raise N7FormatError(f"{path.name}: sha256 changed")
        with pdfplumber.open(path) as pdf:
            ta = re.sub(r"\s+", " ", " ".join((p.extract_text() or "") for p in pdf.pages))
        if sp not in ta:
            raise N7FormatError(f"{path.name}: quoted span for {k!r} not found")
        out[k] = {"source_id": sid, "quoted_span": sp}
    return out


def _step(table: tuple, year: int) -> float:
    out = 0.0
    for y0, v in table:
        if year >= y0:
            out = v
    return out


def ev_battery_collection(eol_year: int) -> float:
    """Share of a four-wheeler EV battery collected and recycled at end of life (A-N7-05)."""
    check_bwmr()
    return EV4W_COLLECTION if eol_year >= EV4W_FROM else 0.0


def ev_recovery_target(year: int) -> float:
    return _step(EV_RECOVERY, year)


def ev_recycled_content(year: int) -> float:
    return _step(EV_RECYCLED_CONTENT, year)


def epr_steel_target(year: int) -> float:
    """Steel-recovery EPR minimum for the financial year starting in `year` (0 before the rules apply)."""
    out = 0.0
    for y0, v in EPR_STEEL:
        if year >= y0:
            out = v
    return out


def recyclability() -> float:
    check_icct()
    return 0.95


@snapshot
@cache
def disposal_kwh() -> float:
    adr = _sheet(G2, "Vehi_ADR")
    if str(adr[61][15]).strip() != "Vehicle Disposal" or "Electricity" not in str(adr[76][0]) \
            or adr[70][15] != 1.0 or "per vehicle" not in str(adr[63][0]):
        raise GreetFormatError("Vehi_ADR: 'Vehicle Disposal' electricity moved")
    return float(adr[76][15]) * greet.KWH_PER_MMBTU


def main() -> int:
    check_icct()
    print(f"GREET vehicle disposal: {disposal_kwh():.0f} kWh electricity per vehicle")
    print("ELV EPR steel minimum:", {y: epr_steel_target(y) for y in (2026, 2030, 2035, 2041)})
    print(f"recyclability {recyclability():.0%} (ICCT ID-424)")
    print(f"BWMR 2022: EV four-wheeler battery collection {ev_battery_collection(2041):.0%} (from FY {EV4W_FROM}-"
          f"{EV4W_FROM - 1999}); recovery {ev_recovery_target(2026):.0%} from 2026-27; recycled content "
          f"{ev_recycled_content(2030):.0%} from 2030-31")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
