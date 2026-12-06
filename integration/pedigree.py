"""Pedigree score (1 best ... 5 worst) -> lognormal uncertainty (PDF §3, §4.4).

Method: pedigree matrix of Weidema & Wesnaes (1996) [PDF ref 16] with the empirically
based uncertainty factors of Ciroth et al. (2016) [PDF ref 17]. Each indicator score
maps to a factor U_i (squared-GSD convention used in ecoinvent v2). Combined:

    GSD^2 = exp( sqrt( (ln U_b)^2 + sum_i (ln U_i)^2 ) )
    sigma_ln = ln(GSD) = 0.5 * sqrt( (ln U_b)^2 + sum_i (ln U_i)^2 )

WS-1 TODO before data freeze: check the factor table below line by line against
Ciroth et al. 2016, Table 6 (Int J LCA 21:1338-1348) and record the check in the
assumptions register. The engine only reads these values through this module.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

# Index 0 = score 1 ... index 4 = score 5
CIROTH_2016: dict[str, tuple[float, float, float, float, float]] = {
    "reliability":   (1.00, 1.54, 1.61, 1.69, 1.69),
    "completeness":  (1.00, 1.03, 1.04, 1.08, 1.08),
    "temporal":      (1.00, 1.03, 1.10, 1.19, 1.29),
    "geographic":    (1.00, 1.04, 1.08, 1.11, 1.11),
    "technological": (1.00, 1.18, 1.65, 2.08, 2.80),
}

DEFAULT_BASIC_UNCERTAINTY = 1.05  # U_b; overridable per exchange in the template


@dataclass(frozen=True)
class Pedigree:
    reliability: int
    completeness: int
    temporal: int
    geographic: int
    technological: int

    def __post_init__(self) -> None:
        for k, v in self.as_dict().items():
            if not (isinstance(v, int) and 1 <= v <= 5):
                raise ValueError(f"pedigree {k} must be an integer 1..5, got {v!r}")

    def as_dict(self) -> dict[str, int]:
        return {
            "reliability": self.reliability,
            "completeness": self.completeness,
            "temporal": self.temporal,
            "geographic": self.geographic,
            "technological": self.technological,
        }

    @property
    def mean(self) -> float:
        """Mean pedigree score, used as DQI_i in Eq. (2)."""
        return sum(self.as_dict().values()) / 5.0


def sigma_ln(p: Pedigree, basic_uncertainty: float = DEFAULT_BASIC_UNCERTAINTY) -> float:
    """Standard deviation of ln(X) for the lognormal distribution of an exchange."""
    if basic_uncertainty < 1.0:
        raise ValueError("basic uncertainty factor must be >= 1")
    s = math.log(basic_uncertainty) ** 2
    for k, score in p.as_dict().items():
        s += math.log(CIROTH_2016[k][score - 1]) ** 2
    return 0.5 * math.sqrt(s)


def gsd(p: Pedigree, basic_uncertainty: float = DEFAULT_BASIC_UNCERTAINTY) -> float:
    """Geometric standard deviation exp(sigma_ln); 1.0 means no uncertainty."""
    return math.exp(sigma_ln(p, basic_uncertainty))
