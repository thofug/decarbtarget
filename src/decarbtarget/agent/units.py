"""Unit normalisation to tCO2e (deterministic; the model reports units as printed)."""

from __future__ import annotations

import re

_FACTORS = [  # (pattern on the normalised unit string, factor to tCO2e); first match wins
    (r"^(g|gram)", 1e-6),
    (r"^(mt|mio\.?t|million t|millionen t|mill\.? t|million metric t)", 1e6),
    (r"^(gt|billion t|bn t)", 1e9),
    (r"^(kt|thousand t|tsd\.? t|1,?000 t|thousand metric t)", 1e3),
    (r"^(t|tonne|metric t|ton)", 1.0),
]


def _norm(unit: str) -> str:
    u = unit.lower().replace("₂", "2").replace("tonnes", "t").replace("tons", "t").replace("tonne", "t")
    u = re.sub(r"\s+", " ", u).strip()
    return u


def factor_to_t(unit: str) -> float | None:
    """Factor that turns a value in ``unit`` into tCO2e; None if the unit is not a mass of CO2(e)."""
    u = _norm(unit)
    if "co2" not in u and "ghg" not in u and not re.match(r"^(t|kt|mt|gt)\b", u):
        return None
    for pat, f in _FACTORS:
        if re.match(pat, u):
            return f
    return None


def to_tco2e(value: float | None, unit: str) -> float | None:
    if value is None:
        return None
    f = factor_to_t(unit)
    return None if f is None else float(value) * f
