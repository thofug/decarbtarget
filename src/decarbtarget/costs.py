"""Cost of closing the gap between the planning round and a target (MAC merit order).

The planning round (forecast) already contains the planned measures and their cost. This
module prices what comes on top: additional measures from the case file, cheapest first.
Gaps no listed measure closes are priced with ``fallback_cost_eur_per_t`` (ramped linearly
from the submission year to the target year); without a fallback they count as infeasible.
Costs are cumulative from the measure start to a cost horizon, discounted to the submission
year at ``discount_rate``. The horizon defaults to the target year; the ladder passes one
common horizon for all rungs (the latest target year), so rungs with earlier target years
keep paying for their measures and fallback at target-year deployment until then
(ASSUMPTION: deployment held, no further scale-up).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .inputs import Company


@dataclass
class GapCost:
    gap_t: float                     # forecast minus target in the target year
    cost_eur: float                  # np.inf if not closable
    used: list[tuple[str, float]] = field(default_factory=list)   # (measure, share deployed)
    fallback_t: float = 0.0          # gap priced at the fallback rate
    fallback_eur: float = 0.0        # part of cost_eur that comes from the fallback rate

    @property
    def feasible(self) -> bool:
        return np.isfinite(self.cost_eur)


def _df(c: Company, year: int) -> float:
    return 1.0 / (1.0 + c.discount_rate) ** max(0, year - c.submission_year)


def _merit(c: Company, cols: list[str], ty: int):
    ms = [m for m in c.measures if set(m.columns) & set(cols) and m.start_year <= ty
          and m.net_share(cols) > 0]
    return sorted(ms, key=lambda m: m.cost_eur_per_t / m.net_share(cols))


def mac_table(c: Company, ty: int) -> "list[dict]":
    """Measures as MAC curve entries: abatement in ``ty`` (gross and net of side effects on all
    scopes), cost per gross and per net tonne, cumulative discounted cost to ``ty``."""
    allc = list(dict.fromkeys(["s1", "s2"] + [f"s3_{i}" for i in range(1, 16)]))
    rows = []
    for m in c.measures:
        if m.start_year > ty:
            continue
        net = m.net_share(allc)
        rows.append({"measure": m.name, "columns": ",".join(m.columns), "start_year": m.start_year,
                     "abatement_t": m.abatement(ty), "net_abatement_t": m.abatement(ty) * net,
                     "cost_eur_per_t": m.cost_eur_per_t,
                     "cost_eur_per_net_t": m.cost_eur_per_t / net if net > 0 else float("inf"),
                     "cum_cost_eur": sum(m.abatement(y) * m.cost_eur_per_t * _df(c, y)
                                         for y in range(m.start_year, ty + 1))})
    return sorted(rows, key=lambda r: r["cost_eur_per_net_t"])


def _measure_cost(c: Company, m, ty: int, horizon: int) -> float:
    """Discounted cost of a measure at full deployment from its start to ``horizon``;
    after ``ty`` the abatement stays at its target-year level."""
    return sum(m.abatement(min(y, ty)) * m.cost_eur_per_t * _df(c, y) for y in range(m.start_year, horizon + 1))


def _fallback_unit(c: Company, ty: int, horizon: int) -> float:
    """Discounted cost of one tonne closed by the fallback rate in ``ty``: ramped linearly from the
    submission year to ``ty``, then held to ``horizon``."""
    start = c.submission_year
    n = max(1, ty - start)
    return sum(min(1.0, (y - start) / n) * c.fallback_cost_eur_per_t * _df(c, y)
               for y in range(start + 1, horizon + 1))


def close_gap(c: Company, cols: list[str], target_ty: float, ty: int, horizon: int | None = None) -> GapCost:
    horizon = max(ty, horizon or ty)
    f_ty = float(c.emissions().loc[ty, cols].sum())
    gap = f_ty - target_ty
    if gap <= 0:
        return GapCost(gap, 0.0)
    remaining, cost, used = gap, 0.0, []
    for m in _merit(c, cols, ty):
        a_ty = m.abatement(ty) * m.net_share(cols)
        if a_ty <= 0:
            continue
        frac = min(1.0, remaining / a_ty)
        cost += frac * _measure_cost(c, m, ty, horizon)
        remaining -= frac * a_ty
        used.append((m.name, frac))
        if remaining <= 1e-9:
            return GapCost(gap, cost, used)
    if c.fallback_cost_eur_per_t is None:
        return GapCost(gap, np.inf, used, remaining)
    fb = remaining * _fallback_unit(c, ty, horizon)
    used.append(("fallback rate", 1.0))
    return GapCost(gap, cost + fb, used, remaining, fb)


def _merit_net(c: Company, cols: list[str], ty: int):
    """Merit order by cost per net tonne (side effects inside ``cols`` reduce the net tonne)."""
    ms = [m for m in _merit(c, cols, ty) if m.net_share(cols) > 0]
    return sorted(ms, key=lambda m: m.cost_eur_per_t / m.net_share(cols))


def max_abatement(c: Company, cols: list[str], ty: int, budget: float,
                  detail: list | None = None, horizon: int | None = None) -> tuple[float, float]:
    """Largest target-year net abatement the budget buys (listed measures, then fallback).
    Returns (abatement in the target year, cost). ``detail`` collects (measure, share, net t in ty)."""
    horizon = max(ty, horizon or ty)
    spent, abated = 0.0, 0.0
    for m in _merit_net(c, cols, ty):
        full = _measure_cost(c, m, ty, horizon)
        if full <= 0:
            continue
        frac = min(1.0, (budget - spent) / full)
        if frac <= 0:
            break
        spent += frac * full
        net = frac * m.abatement(ty) * m.net_share(cols)
        abated += net
        if detail is not None:
            detail.append((m, frac, net))
    if c.fallback_cost_eur_per_t and spent < budget:
        unit = _fallback_unit(c, ty, horizon)
        if unit > 0:
            extra = (budget - spent) / unit
            abated += extra
            spent = budget
            if detail is not None:
                detail.append((None, 1.0, extra))
    return abated, spent
