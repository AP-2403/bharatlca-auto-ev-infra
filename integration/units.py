"""Unit normalisation with pint (PDF §5: every value converted to SI / reference units).

A flow declares one reference unit (must be in REFERENCE_UNITS). Any submitted
exchange unit is converted to that unit; a dimension mismatch is a failed check.
"""
from __future__ import annotations

from functools import lru_cache

import pint

# Reference units a flow may declare. Electricity stays in kWh because Eq. (1) and every
# Indian source (CEA, AIS-039) uses kWh; other energy carriers use MJ.
REFERENCE_UNITS = {
    "kg", "MJ", "kWh", "m^3", "L", "km", "t*km", "item", "m^2", "kg*CO2e",
}


@lru_cache(maxsize=1)
def ureg() -> pint.UnitRegistry:
    r = pint.UnitRegistry()
    # 'item' = dimensionless count (one vehicle, one battery pack, one tyre ...)
    r.define("item = [count] = unit_item")
    r.define("CO2e = [co2e]")
    r.define("tkm = t * km")
    r.define("lakh = 100000")
    return r


class UnitError(ValueError):
    pass


def convert(amount: float, from_unit: str, to_unit: str) -> float:
    """Convert `amount` from `from_unit` to `to_unit`, raising UnitError on mismatch."""
    r = ureg()
    try:
        q = r.Quantity(amount, _clean(from_unit))
        return float(q.to(_clean(to_unit)).magnitude)
    except (pint.errors.DimensionalityError, pint.errors.UndefinedUnitError) as e:
        raise UnitError(f"cannot convert {from_unit!r} to {to_unit!r}: {e}") from e


def check_reference_unit(unit: str) -> None:
    if unit not in REFERENCE_UNITS:
        raise UnitError(f"flow unit {unit!r} is not a reference unit; use one of {sorted(REFERENCE_UNITS)}")


def _clean(u: str) -> str:
    return u.replace("tkm", "t*km").replace("kgCO2e", "kg*CO2e").strip()
