"""Module 4: temperature alignment of a planning round.

Two families, reported side by side because they answer different questions:

(a) Budget-based ("if everyone emitted like this plan"): cumulative plan emissions from
    2026 (plus a tail after the plan horizon) against the company's share of the remaining
    budget; the implied temperature is the warming level whose budget share equals the plan.
    Uses Module 3 allocation; reported for IPCC AR6 and IGCC 2025 budgets.

(b) Pathway-based ("does the plan cut as fast as IPCC pathways"):
    b1  AR6 category benchmark: company reduction vs 2019 in 2030/2040/2050 against the median
        reductions of AR6 categories C1-C8, interpolated to median peak warming.
    b2  CDP-WWF temperature rating V1 regression: T = intercept + slope x LAR.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import data_lib
from .budgets import allocate
from .inputs import Company, S3_CATS

T_MIN, T_MAX = 1.2, 6.0


def plan_series(c: Company, scopes: str = "s12", tail: str = "trend", end_year: int = 2100,
                start_year: int = 2026) -> pd.Series:
    """Plan emissions per year (history + forecast with events), extended by a tail.

    tail = "trend"     linear trend of the last five plan years, floored at zero
           "constant"  last plan value held to ``end_year``
           "net_zero"  linear from the last plan year to 10 % residual in the company
                       net-zero year, then zero (residual assumed neutralised)
    """
    e = c.emissions()
    s = e["s1"] + e["s2"]
    if scopes == "s123":
        s = s + e[S3_CATS].sum(axis=1)
    s = s[s.index >= start_year]
    if s.empty:
        raise ValueError(f"no plan values from {start_year}")
    last = int(s.index.max())
    years = np.arange(last + 1, end_year + 1)
    if tail == "trend":
        k = s.iloc[-5:]
        slope = np.polyfit(k.index.to_numpy(float), k.to_numpy(float), 1)[0] if len(k) > 1 else 0.0
        ext = np.clip(s.iloc[-1] + slope * (years - last), 0, None)
    elif tail == "constant":
        ext = np.full(len(years), s.iloc[-1])
    elif tail == "net_zero":
        nz = max(c.net_zero_year, last + 1)
        resid = 0.1 * s.iloc[-1]
        ext = np.where(years <= nz, s.iloc[-1] + (resid - s.iloc[-1]) * (years - last) / (nz - last), 0.0)
    else:
        raise ValueError("tail must be trend, constant or net_zero")
    return pd.concat([s, pd.Series(ext, index=years)])


def _solve_temperature(c: Company, cum: float, principle: str, **kw) -> float:
    f = lambda t: allocate(c, principle, temperature=t, **kw).budget_t - cum
    lo, hi = T_MIN, T_MAX
    flo, fhi = f(lo), f(hi)
    if flo >= 0:
        return lo
    if fhi < 0:
        return hi
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        if f(mid) >= 0:
            hi = mid
        else:
            lo = mid
    return 0.5 * (lo + hi)


def budget_alignment(c: Company, principles=("grandfathering", "geva", "contraction_convergence"),
                     sources=("ipcc_ar6", "igcc_2025"), scopes: str = "s12", tail: str = "trend",
                     likelihood: float = 0.5) -> pd.DataFrame:
    plan = plan_series(c, scopes, tail)
    cum = float(plan.sum())
    rows = []
    for p in principles:
        for src in sources:
            try:
                t = _solve_temperature(c, cum, p, likelihood=likelihood, source=src, scopes=scopes)
            except ValueError as exc:
                rows.append({"method": f"budget: {p}", "source": src, "temperature": np.nan,
                             "detail": str(exc)})
                continue
            edge = " (at search bound)" if t in (T_MIN, T_MAX) else ""
            rows.append({"method": f"budget: {p}", "source": src, "temperature": round(t, 2),
                         "detail": f"cumulative plan {cum / 1e6:.2f} Mt (tail {tail}), "
                                   f"likelihood {likelihood:.0%}{edge}"})
    return pd.DataFrame(rows)


def ar6_benchmark(c: Company, scopes: str = "s12", tail: str = "trend", ref_year: int = 2019,
                  milestones=(2030, 2040, 2050)) -> pd.DataFrame:
    cat = data_lib.table("ar6_categories.csv")
    e = c.emissions()
    s = e["s1"] + e["s2"] + (e[S3_CATS].sum(axis=1) if scopes == "s123" else 0)
    if ref_year not in s.index:
        ref_year = int(s.index.min())
        note = f"no 2019 data, reference {ref_year} (ASSUMPTION)"
    else:
        note = "reference 2019 (AR6 modelled base year)"
    plan = plan_series(c, scopes, tail)
    rows = []
    for m in milestones:
        if m not in plan.index:
            continue
        red = 1 - plan[m] / s[ref_year]
        col = f"red_{m}"
        x = cat[col].to_numpy(float)
        y = cat["peak_warming"].to_numpy(float)
        order = np.argsort(x)
        t = float(np.interp(red, x[order], y[order]))
        bound = ""
        if red >= x.max():
            bound = " (at or beyond C1)"
        elif red <= x.min():
            bound = " (at or beyond C8)"
        nearest = cat.iloc[int(np.argmin(np.abs(x - red)))]["category"]
        src = "plan" if m <= int(c.emissions().index.max()) else f"tail {tail}"
        rows.append({"method": f"AR6 categories {m}", "source": "IPCC AR6 SPM.2",
                     "temperature": round(t, 2),
                     "detail": f"reduction {red:.0%} vs {ref_year} ({src}); nearest {nearest}{bound}; {note}"})
    return pd.DataFrame(rows)


def cdp_wwf_regression(c: Company, scopes: str = "s12", tail: str = "trend") -> pd.DataFrame:
    reg = data_lib.table("temperature_regression.csv")
    reg = reg[reg["horizon"].isin(["mid", "long"])]
    plan = plan_series(c, scopes, tail)
    e = c.emissions()
    ref = c.last_actual_year
    s = e["s1"] + e["s2"] + (e[S3_CATS].sum(axis=1) if scopes == "s123" else 0)
    rows = []
    for _, r in reg.iterrows():
        ty = min(ref + int(r["max_years"]), 2050)
        if ty not in plan.index:
            continue
        lar = (1 - plan[ty] / s[ref]) / (ty - ref) * 100
        t = r["intercept"] + r["slope"] * lar
        rows.append({"method": f"CDP-WWF {r['version']} {r['horizon']}-term", "source": "CDP-WWF 2020",
                     "temperature": round(float(t), 2),
                     "detail": f"LAR {lar:.2f} %/yr {ref}-{ty}"})
    return pd.DataFrame(rows)


def temperature_alignment(c: Company, scopes: str = "s12", tail: str = "trend", **kw) -> pd.DataFrame:
    parts = [budget_alignment(c, scopes=scopes, tail=tail, **kw),
             ar6_benchmark(c, scopes=scopes, tail=tail),
             cdp_wwf_regression(c, scopes=scopes, tail=tail)]
    df = pd.concat([p for p in parts if not p.empty], ignore_index=True)
    df.attrs["scopes"] = scopes
    df.attrs["tail"] = tail
    return df


def ar6_category_reduction(category: str, year: int) -> float:
    """Median GHG reduction vs 2019 of an AR6 category in ``year`` (linear between milestones)."""
    cat = data_lib.table("ar6_categories.csv").set_index("category").loc[category]
    xs = [2019, 2030, 2040, 2050]
    ys = [0.0, cat["red_2030"], cat["red_2040"], cat["red_2050"]]
    return float(np.interp(year, xs, ys))


def ar6_temperature(reduction: float, year: int) -> float:
    """Median peak warming implied by a reduction vs 2019 in ``year``, interpolated across
    AR6 categories C1-C8 (clamped to the C1 and C8 values)."""
    cat = data_lib.table("ar6_categories.csv")
    x = np.array([ar6_category_reduction(k, year) for k in cat["category"]])
    y = cat["peak_warming"].to_numpy(float)
    order = np.argsort(x)
    return float(np.interp(reduction, x[order], y[order]))
