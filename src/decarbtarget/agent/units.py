"""Unit normalisation to tCO2e (deterministic; the model reports units as printed)."""

from __future__ import annotations

import re

_FACTORS = [  # (pattern on the normalised unit string, factor to tCO2e); first match wins
    (r"^(g|gram)", 1e-6),
    (r"^(mt|mio\.? ?t|million t|millionen t|mill\.? ?t|million metric t)", 1e6),
    (r"^(gt|billion t|bn t)", 1e9),
    (r"^(kt|thousand t|tsd\.? ?t|1[,.]?000 t|thousand metric t)", 1e3),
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


# ---- money ------------------------------------------------------------------------------------
# EUR per unit of currency, annual averages 2025 (ECB reference rates; VERIFY before quoting).
FX_EUR = {"EUR": 1.0, "USD": 0.89, "CHF": 1.07, "GBP": 1.17, "JPY": 0.0059, "SEK": 0.090,
          "DKK": 0.134, "NOK": 0.085, "CNY": 0.124, "KRW": 0.00064, "INR": 0.0104}
EUR_USD = 1.0 / FX_EUR["USD"]   # USD per EUR

_CURRENCY = [("EUR", r"eur|€"), ("USD", r"usd|us\$|\$"), ("CHF", r"chf"), ("GBP", r"gbp|£"),
             ("JPY", r"jpy|yen|¥"), ("SEK", r"sek"), ("DKK", r"dkk"), ("NOK", r"nok"), ("CNY", r"cny|rmb"),
             ("KRW", r"krw"), ("INR", r"inr")]
_SCALE = [(r"\b(bn|billion|billions|mrd\.?|milliarden|b)\b", 1e9), (r"\b(m|mn|mio\.?|million|millions|millionen)\b", 1e6),
          (r"\b(k|thousand|tsd\.?|tausend)\b", 1e3)]


def currency_of(unit: str) -> str | None:
    u = unit.lower()
    for code, pat in _CURRENCY:
        if re.search(pat, u):
            return code
    return None


def money_factor(unit: str) -> float:
    if re.search(r"\bt(eur|€|usd|chf)\b|\bt€", unit.lower()):   # German TEUR = thousand euro
        return 1e3
    u = unit.lower().replace("€", " € ").replace("$", " $ ")
    for pat, f in _SCALE:
        if re.search(pat, u):
            return f
    return 1.0


def to_eur(value: float | None, unit: str) -> tuple[float | None, str | None]:
    """Amount in EUR and the currency found; None if the unit names no known currency."""
    if value is None:
        return None, None
    cur = currency_of(unit)
    if cur is None:
        return None, None
    return float(value) * money_factor(unit) * FX_EUR[cur], cur


def to_count(value: float | None, unit: str) -> float | None:
    """Headcount or FTE as a plain number (handles 'thousand employees')."""
    if value is None:
        return None
    return float(value) * money_factor(unit)
