"""Gap-filling order (Round 1 PDF §5, Integration):

  1 Indian value at matching state and year
  2 Indian value adjusted in time or place
  3 Indian disclosure via N3 (AI-assisted curation, human-approved)
  4 international proxy re-run with Indian energy
  5 flagged ML estimate (never used for headline results)

Every process carries its level (`process.gapfill_level`). This module

  * select_provider(): when several processes supply the same product and the exchange names none, picks one in this
    order, then by same state, then by nearest year (A-INT-03); level 5 only when explicitly allowed;
  * min_level() / check(): the integration check that a declared level is not better than its data allow (A-INT-04)
    and that a pedigree does not claim more than its source (A-INT-05);
  * headline_guard(): refuses a headline result whose supply chain uses a level-5 process.

Assumptions register:
  A-INT-03  Among equal levels the provider in the consumer's own state wins, then national ('IN') data, then other
          places; then the nearest reference year. A tie on all
          three is not broken arbitrarily: the exchange must name its provider.
  A-INT-04  A process using any Tier 3 (international proxy) source, or located outside India, is level 4 or worse; one
          with a value extracted by N3 (extractor 'n3-*') is level 3 or worse; a process marked ML-estimated
          (`ml_estimate`) is level 5 and must also be flagged synthetic or estimated in every view. Synthetic test
          data (is_synthetic) is exempt from the tier rule: it is already flagged everywhere and never real data.
  A-INT-05  The pedigree must agree with the source: a value taken from a Tier 3 (international proxy) source cannot
          score geographic 1 or 2 (data from the area under study or a larger area containing it). It scores 3 at
          best (a technical ratio such as a yield or loss factor, applied to an Indian input), 4 for a proxy re-run
          with Indian energy, 5 as published. Synthetic test data is exempt (flagged, never approved, A-PV-02).
"""
from __future__ import annotations

from collections.abc import Iterable

LEVELS = {1: "Indian value, matching state and year", 2: "Indian value adjusted in time or place",
          3: "Indian disclosure via N3", 4: "International proxy re-run with Indian energy",
          5: "Flagged ML estimate (never in headline results)"}


class HeadlineError(ValueError):
    """A headline result would rest on a level-5 (ML-estimated) process."""


def _indian(state: str | None) -> bool:
    return bool(state) and (state == "IN" or state.startswith("IN-"))


def _place_rank(provider: str | None, consumer: str | None) -> int:
    return 0 if provider == consumer else 1 if provider == "IN" and _indian(consumer) else 2


def select_provider(candidates: Iterable, state: str | None, year: int | None, allow_ml: bool = False):
    """The provider to use, from objects with .id, .gapfill_level, .state_code and .year (None if none qualifies)."""
    ok = [c for c in candidates if allow_ml or getattr(c, "gapfill_level", 1) < 5]

    def rank(c):
        return (getattr(c, "gapfill_level", 1), _place_rank(c.state_code, state),
                abs((getattr(c, "year", None) or 0) - (year or 0)) if year else 0)
    ok.sort(key=rank)
    if not ok or (len(ok) > 1 and rank(ok[0]) == rank(ok[1])):
        return None                       # nothing qualifies, or a genuine tie: the template must name the provider
    return ok[0]


def min_level(process: dict, tiers: dict[str, int]) -> int:
    """Best level a template process can claim from its own data (A-INT-04)."""
    if process.get("ml_estimate"):
        return 5
    lvl = 1
    if process.get("is_synthetic"):
        return lvl
    for e in process["exchanges"]:
        for c in [e, *e.get("candidates", [])]:
            if tiers.get(c["provenance"]["source_id"], 3) >= 3:
                lvl = max(lvl, 4)
            if str(c["provenance"].get("extractor", "")).startswith("n3"):
                lvl = max(lvl, 3)
    if not _indian(process.get("state_code")):
        lvl = max(lvl, 4)
    return lvl


def check(process: dict, tiers: dict[str, int]) -> str | None:
    """Error message if the declared level is better than min_level, else None."""
    declared, need = int(process.get("gapfill_level", 1)), min_level(process, tiers)
    if declared < need:
        return (f"{process['id']}: gap-filling level {declared} declared but its data allow level {need} at best "
                f"({LEVELS[need]}; A-INT-04)")
    if declared == 5 and not process.get("is_synthetic") and not process.get("ml_estimate"):
        return f"{process['id']}: level 5 must be flagged ml_estimate (A-INT-04)"
    if not process.get("is_synthetic"):
        for e in process["exchanges"]:
            geo = int((e.get("pedigree") or {}).get("geographic", 5))
            if tiers.get(e["provenance"]["source_id"], 3) >= 3 and geo < 3:
                return (f"{process['id']} / {e['flow_id']}: geographic pedigree {geo} with a Tier 3 (international "
                        f"proxy) source; 3 at best (A-INT-05)")
    return None


def headline_guard(levels: dict[str, int], used: Iterable[str]) -> None:
    """Raise HeadlineError if any process in `used` (supply chain with non-zero activity) is level 5."""
    bad = sorted(p for p in used if levels.get(p, 1) >= 5)
    if bad:
        raise HeadlineError(f"ML-estimated processes {bad} cannot enter a headline result (PDF §5 gap-filling order)")
