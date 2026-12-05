"""Target arithmetic shared by all modules.

aca_v131         SBTi CNZS V1.3.1 Method Appendix, Equations 1-10 (dynamic ACA)
aca_v131_s12     combined scope 1+2 target: weighted initial rate, floor after aggregation
linear_residual  CNZS V2.0: linear trajectory from the base year to a residual level
intensity_yoy    constant year-on-year intensity reduction
sda_intensity    Sectoral Decarbonisation Approach (convergence, Krabbe et al. 2015)
"""

from __future__ import annotations

from dataclasses import dataclass, asdict

import numpy as np
import pandas as pd


@dataclass
class AbsoluteTarget:
    base_year: int
    target_year: int
    e_base: float
    e_target: float
    reduction: float          # from base year to target year
    larr: float               # linear annual reduction rate, base to target year
    floor_applied: bool = False
    ambition_floor: bool = False
    note: str = ""

    def path(self, year: int) -> float:
        """Emissions on the linear target path (Method Appendix Eq. 7 for any year)."""
        if year <= self.base_year:
            return self.e_base
        return self.e_base * (1.0 - self.larr * (year - self.base_year))

    def as_dict(self) -> dict:
        return asdict(self)


def aca_v131(e_by: float, e_mry: float, by: int, mry: int, ty: int,
             nza: float, nzy: int, larr_min: float, company_nzy: int | None = None,
             initial_rate: float | None = None) -> AbsoluteTarget:
    """Dynamic absolute contraction, CNZS V1.3.1 Method Appendix V1.1 (Nov 2026).

    initial_rate overrides Eq. 1 (used for the weighted combined scope 1+2 rate).
    """
    if not by <= mry < ty:
        raise ValueError(f"need base year <= most recent year < target year, got {by}, {mry}, {ty}")
    if e_by <= 0:
        return AbsoluteTarget(by, ty, e_by, 0.0, 0.0, 0.0, note="no base year emissions")
    nz = min(nzy, company_nzy) if company_nzy else nzy
    d_i = initial_rate if initial_rate is not None else nza / (nz - mry)          # Eq. 1
    ta_i = d_i * (ty - mry)                                                       # Eq. 2
    te_i = e_mry * (1.0 - ta_i)                                                   # Eq. 3
    ta_c = (e_by - te_i) / e_by                                                   # Eq. 4
    rate = max(larr_min, ta_c / (ty - by))                                        # Eq. 5
    floor = rate == larr_min and ta_c / (ty - by) < larr_min
    ta_adj = rate * (ty - by)                                                     # Eq. 6
    amb_floor = False
    if ta_adj > nza:                                                              # Eq. 9
        rtd = 1.0 - e_mry / e_by
        ta_adj = rtd + (nza - rtd) / (nz - mry) * (ty - mry)                      # Eq. 10
        rate = ta_adj / (ty - by)
        amb_floor = True
    return AbsoluteTarget(by, ty, e_by, e_by * (1.0 - ta_adj), ta_adj, rate, floor, amb_floor)


def aca_v131_s12(s1_by: float, s2_by: float, s1_mry: float, s2_mry: float,
                 by: int, mry: int, ty: int, p1: dict, p2: dict,
                 company_nzy: int | None = None) -> AbsoluteTarget:
    """Combined scope 1+2: initial rate weighted by the most recent year inventory (FAQ 2.1);
    the 4.2 % minimum applies after aggregation (FAQ 2.2). For the ambition floor (Eq. 10)
    the weighted net-zero ambition and the scope 1 net-zero year are used (ASSUMPTION)."""
    tot = s1_mry + s2_mry
    w1 = s1_mry / tot if tot > 0 else 0.5
    nz1 = min(p1["nzy"], company_nzy) if company_nzy else p1["nzy"]
    nz2 = min(p2["nzy"], company_nzy) if company_nzy else p2["nzy"]
    d1 = p1["nza"] / (nz1 - mry)
    d2 = p2["nza"] / (nz2 - mry)
    rate0 = w1 * d1 + (1 - w1) * d2
    nza = w1 * p1["nza"] + (1 - w1) * p2["nza"]
    t = aca_v131(s1_by + s2_by, tot, by, mry, ty, nza, nz1, p1["larr_min"],
                 initial_rate=rate0)
    t.note = f"weights s1 {w1:.2f} / s2 {1 - w1:.2f}"
    return t


def linear_residual(e_by: float, by: int, ty: int, nza: float, nzy: int,
                    company_nzy: int | None = None) -> AbsoluteTarget:
    """CNZS V2.0 (C10.2a, C12.2b, C15.1): linear from base year to (1 - nza) by the net-zero year."""
    nz = min(nzy, company_nzy) if company_nzy else nzy
    if ty >= nz:
        red = nza
    else:
        red = nza * (ty - by) / (nz - by)
    rate = red / (ty - by) if ty > by else 0.0
    return AbsoluteTarget(by, ty, e_by, e_by * (1 - red), red, rate)


def intensity_yoy(i_by: float, by: int, ty: int, rate: float) -> tuple[float, float]:
    """Returns (target intensity, total reduction) for a constant year-on-year reduction."""
    i_ty = i_by * (1 - rate) ** (ty - by)
    return i_ty, 1 - i_ty / i_by if i_by else 0.0


def _interp(series: pd.Series, year: int) -> float:
    return float(np.interp(year, series.index.values.astype(float), series.values))


def sda_intensity(i_c_by: float, by: int, ty: int, pathway: pd.Series,
                  market_share_factor: float = 1.0, end_year: int = 2050) -> float:
    """Sectoral Decarbonisation Approach (Krabbe et al. 2015, SBTi SDA method):
    I_c(ty) = (I_c(by) - I_s(end)) * p(ty) * m(ty) + I_s(end)
    p(ty) = (I_s(ty) - I_s(end)) / (I_s(by) - I_s(end))
    m(ty) = market share parameter (company share by / company share ty); 1 = grows with sector.
    """
    i_end = _interp(pathway, end_year)
    i_s_by = _interp(pathway, by)
    i_s_ty = _interp(pathway, ty)
    p = (i_s_ty - i_end) / (i_s_by - i_end) if i_s_by != i_end else 0.0
    return (i_c_by - i_end) * p * market_share_factor + i_end


def lce_alignment(share_by: float, by: int, ty: int, full_year: int) -> float:
    """Low-carbon electricity share on a linear trajectory to 100 % in ``full_year``."""
    if ty >= full_year:
        return 1.0
    return share_by + (1 - share_by) * (ty - by) / (full_year - by)


def re_milestone(milestones: dict, ty: int) -> float:
    ys = sorted(int(y) for y in milestones)
    return float(np.interp(ty, ys, [milestones[y] for y in ys]))
