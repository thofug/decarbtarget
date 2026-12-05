"""Module 2: choose submission year, base year, target year and scope 3 boundary.

The search enumerates every combination the rulebook allows, computes the SBTi minimum
target for scope 1+2 and scope 3, and compares it with the forecast (events applied).
Three objectives (all to be minimised, normalised by base year emissions so that
candidates with different target years compare):

  gap_pct      forecast minus target in the target year (negative = over-delivery)
  cum_gap_pct  forecast emissions above the linear target path, summed over the years after
               the most recent year, per year
  -achieved_larr  annual linear reduction the forecast delivers from base to target year;
               the largest value among candidates that meet the minimum is the most
               ambitious target the plan can carry (headroom = achieved - required reduction)

Each candidate also carries validation-risk flags, because a choice that fails validation or
triggers a recalculation is worth nothing.
"""

from __future__ import annotations

from itertools import product

import numpy as np
import pandas as pd

from . import data_lib
from .inputs import Company, S3_CATS
from .methods import s3_significant
from .pathways import AbsoluteTarget, aca_v131, aca_v131_s12, linear_residual

COVID_YEARS = {2020, 2021}


def _rulebooks_for(sub: int) -> list[str]:
    out = []
    if sub <= 2027:          # V1.3.1 submissions until 31 Jan 2028
        out.append("v1.3.1")
    if sub >= 2027:          # V2.0 validations from 1 Feb 2027
        out.append("v2.0")
    return out


def base_year_risk(series: pd.Series, by: int, watch: float = 0.05,
                   high: float = 0.10) -> tuple[float, list[str]]:
    """Deviation of the base year from the median of its neighbours (+-2 years, actuals only).
    V1.3.1 does not accept multi-year averages (C16), so an outlier stays an outlier."""
    neigh = [series[y] for y in range(by - 2, by + 3) if y != by and y in series.index]
    flags = []
    dev = float(series[by] / np.median(neigh) - 1) if neigh else 0.0
    if dev > high:
        flags.append(f"base year {dev:+.0%} above neighbours: high representativeness risk")
    elif dev > watch:
        flags.append(f"base year {dev:+.0%} above neighbours: prepare a justification")
    if by in COVID_YEARS:
        flags.append("COVID-affected base year")
    return dev, flags


def _cum_gap(fc: pd.Series, target: AbsoluteTarget, start: int) -> float:
    years = [y for y in range(start + 1, target.target_year + 1) if y in fc.index]
    return float(sum(max(0.0, fc[y] - target.path(y)) for y in years))


def _row(group, rid, sub, by, mry, ty, t: AbsoluteTarget, fc: pd.Series, cover, flags,
         info) -> dict:
    f_ty = float(fc.get(ty, np.nan))
    achieved = 1 - f_ty / t.e_base if t.e_base else np.nan
    cum = _cum_gap(fc, t, mry)
    return {
        "group": group, "rulebook": rid, "submission": sub, "base_year": by, "mry": mry,
        "target_year": ty, "e_base": t.e_base, "target": t.e_target, "forecast_ty": f_ty,
        "required_red": t.reduction, "achieved_red": achieved, "headroom": achieved - t.reduction,
        "achieved_larr": achieved / (ty - by) if ty > by else np.nan,
        "gap_ty": f_ty - t.e_target, "cum_gap": cum, "larr": t.larr,
        # normalised objectives, comparable across target years
        "gap_pct": (f_ty - t.e_target) / t.e_base if t.e_base else np.nan,
        "cum_gap_pct": cum / (t.e_base * (ty - mry)) if t.e_base else np.nan,
        "floor": t.floor_applied, "coverage": ",".join(c.replace("s3_", "") for c in cover),
        "risk": "; ".join(flags), "info": "; ".join(info),
    }


def _s3_cover_v131(e: pd.DataFrame, by: int, mry: int, ty: int, minimum: float,
                   cats: list[str]) -> list[str]:
    """Exclude the categories that grow most (forecast TY / MRY) while keeping >= minimum
    coverage of MRY scope 3. Greedy; exact enumeration for up to 12 categories."""
    vm = e.loc[mry, cats].to_numpy(float)
    vt = e.loc[ty, cats].to_numpy(float)
    tot = vm.sum()
    if tot <= 0:
        return cats
    if len(cats) <= 12:
        # score = forecast at TY relative to the MRY level of the covered set (lower = easier)
        masks = np.array(list(product([0, 1], repeat=len(cats))), dtype=float)
        cov = masks @ (vm / tot)
        denom = masks @ vm
        ok = (cov >= minimum - 1e-12) & (denom > 0)
        score = np.where(ok, (masks @ vt) / np.where(denom > 0, denom, 1), np.inf)
        best = masks[int(np.argmin(score))]
        return [c for c, m in zip(cats, best) if m]
    share = dict(zip(cats, vm / tot))
    growth = {c: (t / m if m > 0 else 0.0) for c, m, t in zip(cats, vm, vt)}
    keep = sorted(cats, key=lambda c: growth[c])
    out, acc = [], 0.0
    for c in keep:
        out.append(c)
        acc += share[c]
        if acc >= minimum:
            break
    return out


def candidates(c: Company, structural_threshold: float = 0.05) -> pd.DataFrame:
    e = c.emissions()
    hist_tot = c.history[["s1", "s2"]].sum(axis=1)
    subs = c.submission_years or [c.submission_year]
    last_fc = int(e.index.max())
    cats = c.s3_cols_present()
    rows = []
    for sub in subs:
        for rid in _rulebooks_for(sub):
            rb = data_lib.rulebook(rid)
            if rid == "v1.3.1":
                lag = rb["most_recent_year"]["max_lag_years"]
                mrys = [y for y in range(sub - lag, sub) if y in e.index]
                combos = [(by, mry, ty) for mry in mrys
                          for by in range(rb["base_year"]["earliest"], mry + 1) if c.is_actual(by)
                          for ty in range(sub + rb["target_year"]["min_years_from_submission"],
                                          sub + rb["target_year"]["max_years_from_submission"] + 1)
                          if ty <= last_fc]
            else:
                mrys = [y for y in (sub - 1, sub - 2) if y in e.index]
                cyc = rb["target_year"]["cycle_years"]
                tys = range(1, cyc + 1) if c.first_cycle else [cyc]
                combos = [(mry, mry, mry + k) for mry in mrys for k in tys if mry + k <= last_fc]
            for by, mry, ty in combos:
                flags, info = [], []
                if not c.is_actual(mry):
                    info.append("MRY is a forecast year")
                if rid == "v2.0" and ty - mry < data_lib.rulebook(rid)["target_year"]["cycle_years"]:
                    info.append("shorter first cycle (C9.2a): next 5-year cycle follows directly")
                if rid == "v1.3.1" and by in hist_tot.index:
                    _, f = base_year_risk(hist_tot, by)
                    flags += f
                for ev in c.events:
                    if ev.structural and by < ev.year <= ty and abs(ev.change) >= structural_threshold:
                        flags.append(f"'{ev.name}' forces base year recalculation (>= 5 %)")
                # scope 1+2
                fc12 = e["s1"] + e["s2"]
                if rid == "v1.3.1":
                    a = rb["aca"]
                    t = aca_v131_s12(e.loc[by, "s1"], e.loc[by, "s2"], e.loc[mry, "s1"], e.loc[mry, "s2"],
                                     by, mry, ty, a["scope1"], a["scope2"], c.net_zero_year)
                else:
                    lr = rb["linear_residual"]
                    t1 = linear_residual(e.loc[by, "s1"], by, ty, **lr["scope1"], company_nzy=c.net_zero_year)
                    t2 = linear_residual(e.loc[by, "s2"], by, ty, **lr["scope2"], company_nzy=c.net_zero_year)
                    eb = t1.e_base + t2.e_base
                    et = t1.e_target + t2.e_target
                    red = 1 - et / eb if eb else 0.0
                    t = AbsoluteTarget(by, ty, eb, et, red, red / (ty - by))
                rows.append(_row("S1+2", rid, sub, by, mry, ty, t, fc12, [], flags, info))
                # scope 3
                if not cats:
                    continue
                if rid == "v1.3.1":
                    cover = _s3_cover_v131(e, by, mry, ty, rb["scope3"]["near_term_coverage"], cats)
                    p = rb["aca"]["scope3_wb2c"]
                    t3 = aca_v131(float(e.loc[by, cover].sum()), float(e.loc[mry, cover].sum()),
                                  by, mry, ty, p["nza"], p["nzy"], p["larr_min"], c.net_zero_year)
                else:
                    tot = float(e.loc[mry, cats].sum())
                    shares = {x: e.loc[mry, x] / tot for x in cats}
                    cover = s3_significant(shares, rb["coverage"]["scope3_significant_category"])
                    lr = rb["linear_residual"]["scope3"]
                    t3 = linear_residual(float(e.loc[by, cover].sum()), by, ty, **lr,
                                         company_nzy=c.net_zero_year)
                f3 = [f for f in flags if "base year" not in f]
                if rid == "v1.3.1" and by in c.history.index:
                    f3 += base_year_risk(c.history[cover].sum(axis=1), by)[1]
                rows.append(_row("S3", rid, sub, by, mry, ty, t3, e[cover].sum(axis=1), cover, f3, info))
    return pd.DataFrame(rows)


def pareto(df: pd.DataFrame, cols=("gap_pct", "cum_gap_pct", "neg_larr")) -> pd.Series:
    """Boolean mask of non-dominated rows (all objectives minimised)."""
    x = df.assign(neg_larr=-df["achieved_larr"])[list(cols)].to_numpy()
    n = len(x)
    keep = np.ones(n, dtype=bool)
    for i in range(n):
        if not keep[i]:
            continue
        dom = np.all(x <= x[i], axis=1) & np.any(x < x[i], axis=1)
        if dom.any():
            keep[i] = False
    return pd.Series(keep, index=df.index)


def optimise(c: Company, short_cycles: bool = False) -> dict:
    """Run the search and return per group: all candidates, Pareto set, best per objective.

    Shorter V2 first cycles (C9.2a) stay in the table but are not picked unless
    ``short_cycles`` is True: a one-year target looks easy only because the next five-year
    cycle follows directly."""
    df = candidates(c)
    out = {"all": df}
    for g in ("S1+2", "S3"):
        sub = df[df["group"] == g].reset_index(drop=True)
        if sub.empty:
            continue
        sub["pareto"] = pareto(sub)
        clean = sub[sub["risk"] == ""]
        if not short_cycles:
            clean = clean[~clean["info"].str.contains("shorter first cycle")]
        pick = clean if not clean.empty else sub
        feas = pick[pick["gap_pct"] <= 0]
        out[g] = {
            "table": sub,
            "best_gap": pick.loc[pick["gap_pct"].idxmin()],
            "best_cum": pick.loc[pick["cum_gap_pct"].idxmin()],
            "best_ambition": (feas.loc[feas["achieved_larr"].idxmax()] if not feas.empty else None),
            "pareto": sub[sub["pareto"]].sort_values("gap_pct"),
        }
    return out
