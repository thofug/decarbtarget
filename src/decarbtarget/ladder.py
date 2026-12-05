"""Target ladder: the highest ambition the cost limit allows.

Workflow (the entry point of ``decarbtarget run``):
1. The case file holds the assumptions: planning round (forecast incl. planned measures),
   events, additional measures with cost, and the maximum additional cost.
2. Build SBTi target options from the highest ambition down to the SBTi minimum, for every
   rulebook open in the submission year.
3. Add alternative targets outside SBTi (AR6 category pathways, carbon budget pathways),
   keeping only those less ambitious than the SBTi minimum.
4. Price each rung with the MAC merit order (``costs.py``); recommend the first rung, in
   order of ambition, whose additional cost stays within the limit.
Every rung carries an implied temperature (AR6 interpolation) so that SBTi and alternative
targets compare on one scale.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import data_lib
from .alignment import ar6_category_reduction, ar6_temperature  # noqa: F401
from .budgets import allocate
from .costs import close_gap, max_abatement
from .inputs import Company
from .methods import company_category_v2, default_years, s3_significant
from .pathways import aca_v131, aca_v131_s12, linear_residual, sda_intensity
from .timing import _rulebooks_for, _s3_cover_v131

AR6_ALTERNATIVES = ["C1", "C2", "C3", "C4", "C5"]
CTB_RATE = 0.07   # EU Climate Transition / Paris-aligned Benchmark self-decarbonisation rate
BUDGET_ALTERNATIVES = [("grandfathering", t) for t in (1.5, 1.7, 2.0, 2.5)] + \
                      [("geva", t) for t in (1.5, 1.7, 2.0, 2.5)]


@dataclass
class Rung:
    family: str          # "SBTi", "Alternative" or "Own"
    label: str
    rulebook: str
    base_year: int
    target_year: int
    s12_target: float
    s3_target: float | None
    s3_cover: list[str]
    note: str = ""
    nzy: int | None = None      # net-zero year behind the rung (None = company net-zero year)
    sda_by: int | None = None   # base year of an SDA S1+2 target: the tail follows the sector pathway


def _ref_year(c: Company) -> int:
    return 2019 if 2019 in c.history.index else int(c.history.index.min())


def _sda_s12(c: Company, by: int, ty: int) -> float | None:
    """Absolute S1+2 target in ``ty`` from the SDA intensity pathway times forecast activity."""
    info = c.sector_info()
    key, act = info.get("sda"), c.sda_activity
    path = data_lib.sda_pathway(key) if key else None
    if path is None or not act or act not in c.activity.columns or by not in c.activity.index \
            or ty not in c.activity.index:
        return None
    e = c.emissions()
    i_by = (e.loc[by, "s1"] + e.loc[by, "s2"]) / c.activity.loc[by, act]
    return float(sda_intensity(i_by, by, ty, path) * c.activity.loc[ty, act])


def _sbti_rungs(c: Company) -> list[Rung]:
    e = c.emissions()
    cats = c.s3_cols_present()
    out = []
    for rid in _rulebooks_for(c.submission_year):
        rb = data_lib.rulebook(rid)
        by, mry, ty = default_years(c, rid)
        if rid == "v1.3.1":
            tot = c.totals(mry)
            s3_req = bool(cats) and tot["s3"] / tot["total"] >= rb["scope3"]["trigger_share_of_total"]
            cover = _s3_cover_v131(e, by, mry, ty, rb["scope3"]["near_term_coverage"], cats) if s3_req else []
            a = rb["aca"]
            sda = _sda_s12(c, by, ty) if c.sector_info().get("sda_mandatory") else None
            for label, nzy, s3key in (("SBTi V1.3.1: 1.5 °C all scopes, net zero 2040", 2040, "scope3_15c"),
                                      ("SBTi V1.3.1: 1.5 °C all scopes, net zero 2050", 2050, "scope3_15c"),
                                      ("SBTi V1.3.1 minimum: S1+2 1.5 °C, S3 well-below 2 °C", 2050,
                                       "scope3_wb2c")):
                t12 = aca_v131_s12(e.loc[by, "s1"], e.loc[by, "s2"], e.loc[mry, "s1"], e.loc[mry, "s2"],
                                   by, mry, ty, a["scope1"], a["scope2"], nzy)
                t3 = None
                if cover:
                    p = a[s3key]
                    t3 = aca_v131(float(e.loc[by, cover].sum()), float(e.loc[mry, cover].sum()), by, mry, ty,
                                  p["nza"], p["nzy"], p["larr_min"], nzy).e_target
                if sda is not None:
                    out.append(Rung("SBTi", "SBTi V1.3.1: 1.5 °C, sector pathway (SDA, mandatory)", rid, by, ty,
                                    sda, t3, cover, note="S1+2 from SDA intensity (indicative pathway, "
                                                         "ASSUMPTION) x forecast activity", nzy=nzy, sda_by=by))
                    if not cover:
                        break
                else:
                    out.append(Rung("SBTi", label, rid, by, ty, t12.e_target, t3, cover, nzy=nzy))
        else:
            cat, _ = company_category_v2(c)
            cover = []
            if cats and cat == "A":
                tot3 = float(e.loc[mry, cats].sum())
                cover = s3_significant({x: e.loc[mry, x] / tot3 for x in cats},
                                       rb["coverage"]["scope3_significant_category"])
            lr = rb["linear_residual"]
            for label, nzy in (("SBTi V2.0: net zero 2040", 2040), ("SBTi V2.0 minimum: net zero 2050", 2050)):
                t12 = sum(linear_residual(e.loc[by, col], by, ty, **lr[sc], company_nzy=nzy).e_target
                          for col, sc in (("s1", "scope1"), ("s2", "scope2")))
                t3 = (linear_residual(float(e.loc[by, cover].sum()), by, ty, **lr["scope3"],
                                      company_nzy=nzy).e_target if cover else None)
                out.append(Rung("SBTi", label, rid, by, ty, t12, t3, cover,
                                note=f"Category {cat}", nzy=nzy))
    return out


def _alternative_rungs(c: Company, ty: int) -> list[Rung]:
    e = c.emissions()
    cats = c.s3_cols_present()
    ref = _ref_year(c)
    e12_ref = float(e.loc[ref, ["s1", "s2"]].sum())
    e3_ref = float(e.loc[ref, cats].sum()) if cats else 0.0
    out = []
    for k in AR6_ALTERNATIVES:
        red = ar6_category_reduction(k, ty)
        label = data_lib.table("ar6_categories.csv").set_index("category").loc[k, "label"]
        out.append(Rung("Alternative", f"IPCC AR6 {k} pathway ({label})", "AR6", ref, ty,
                        e12_ref * (1 - red), e3_ref * (1 - red) if cats else None, cats,
                        note=f"{red:.0%} below {ref}"))
    last = c.last_actual_year
    e12_last = float(e.loc[last, ["s1", "s2"]].sum())
    e3_last = float(e.loc[last, cats].sum()) if cats else 0.0
    for principle, t in BUDGET_ALTERNATIVES:
        try:
            r = allocate(c, principle, temperature=t, scopes="s12")
        except ValueError:
            continue
        rel = float(r.pathway.get(ty, 0.0)) / r.e_ref if r.e_ref else 0.0
        out.append(Rung("Alternative", f"Carbon budget {t} °C, {principle}", "IPCC AR6 budget", last, ty,
                        e12_last * rel, e3_last * rel if cats else None, cats,
                        note=f"{1 - rel:.0%} below {last}; linear budget pathway"))
    return out


def ndc_reduction(region: str, year: int) -> float:
    """Pledged reduction vs 2019 in ``year`` (linear 2019-2030-2035, extended at the 2030-35 slope)."""
    t = data_lib.table("ndc_pathways.csv").set_index("region")
    r = t.loc[region if region in t.index else "World"]
    r30, r35 = float(r["red_2030"]), float(r["red_2035"])
    if year <= 2030:
        return r30 * (year - 2019) / 11
    return r30 + (r35 - r30) * (year - 2030) / 5


def _policy_rungs(c: Company, ty: int) -> list[Rung]:
    """Alternatives used by investors and regulators: EU benchmark rate and national pledges."""
    e = c.emissions()
    cats = c.s3_cols_present()
    last = c.last_actual_year
    f = (1 - CTB_RATE) ** (ty - last)
    out = [Rung("Alternative", "EU Climate Transition Benchmark rate (7 % p.a.)", "EU BMR", last, ty,
                float(e.loc[last, ["s1", "s2"]].sum()) * f,
                float(e.loc[last, cats].sum()) * f if cats else None, cats,
                note=f"{1 - f:.0%} below {last}; Delegated Regulation (EU) 2020/1818 Art. 7")]
    w = c.sales_regions or {c.region: 1.0}
    tot = sum(w.values())
    red = sum(v / tot * ndc_reduction(k, ty) for k, v in w.items())
    ref = _ref_year(c)
    out.append(Rung("Alternative", "National pledges, sales-weighted (TPI-type)", "NDC", ref, ty,
                    float(e.loc[ref, ["s1", "s2"]].sum()) * (1 - red),
                    float(e.loc[ref, cats].sum()) * (1 - red) if cats else None, cats,
                    note=f"{red:.0%} below {ref}; weights " + ", ".join(f"{k} {v / tot:.0%}" for k, v in w.items())))
    return out


def _own_rung(c: Company, ty: int, horizon: int | None = None) -> Rung | None:
    """Own target: planning round plus everything the cost limit buys (merit order over all scopes)."""
    if c.max_additional_cost_eur is None:
        return None
    e = c.emissions()
    cats = c.s3_cols_present()
    cols = ["s1", "s2"] + cats
    det: list = []
    max_abatement(c, cols, ty, c.max_additional_cost_eur, det, horizon=horizon)
    f12 = float(e.loc[ty, ["s1", "s2"]].sum())
    f3 = float(e.loc[ty, cats].sum()) if cats else 0.0
    a12 = sum(n for m, _, n in det if m is not None and set(m.columns) <= {"s1", "s2"})
    a3 = sum(n for m, _, n in det if m is not None and not set(m.columns) <= {"s1", "s2"})
    fb = sum(n for m, _, n in det if m is None)
    share12 = f12 / (f12 + f3) if f12 + f3 else 1.0
    a12, a3 = a12 + fb * share12, a3 + fb * (1 - share12)
    return Rung("Own", "Own target: planning round + full cost limit", "own", c.last_actual_year, ty,
                max(0.0, f12 - a12), max(0.0, f3 - a3) if cats else None, cats,
                note="self-derived; not third-party validated; disclose method (ISO/DIS 14060 asks for "
                     "a third-party pathway)")


def _temp_ar6(c: Company, r: Rung) -> float:
    """AR6 reading: reduction vs 2019 over the covered scopes in the target year."""
    e = c.emissions()
    ref = _ref_year(c)
    cols = ["s1", "s2"] + list(r.s3_cover if r.s3_target is not None else [])
    ref_e = float(e.loc[ref, cols].sum())
    tgt = r.s12_target + (r.s3_target or 0.0)
    return ar6_temperature(1 - tgt / ref_e, r.target_year) if ref_e else np.nan


RESIDUAL = 0.10   # residual share in the net-zero year, then neutralised (SBTi long-term 90 %)


def rung_path(c: Company, r: Rung, start: int = 2026, end: int = 2100) -> pd.Series:
    """All-scope emissions path implied by a rung, from ``start`` to ``end``.

    Covered groups run linearly from the last actual year to the target, uncovered scope 3
    categories follow the planning round to the target year. After the target year every rung,
    SBTi or not, continues the pace of its own target path (never rising) until it reaches a
    residual of 10 % of the last actual value; from then on removals neutralise the residual
    (net zero), so net emissions are zero. A rung with no reduction stays flat. Why the same tail for all: a net-zero year is a
    commitment, not a pathway; giving only SBTi rungs a path to zero would rank rungs by their
    label instead of the tonnes they cut. The net-zero year is reported in its own column.
    ASSUMPTION: linear segments."""
    e = c.emissions()
    cats = c.s3_cols_present()
    last, ty = c.last_actual_year, r.target_year
    cover = list(r.s3_cover) if r.s3_target is not None else []
    groups = [(["s1", "s2"], r.s12_target)]
    if cover:
        groups.append((cover, r.s3_target))
    rest = [x for x in cats if x not in cover]
    years = np.arange(start, end + 1)
    total = np.zeros(len(years))
    for cols, tgt in groups + ([(rest, None)] if rest else []):
        a = float(e.loc[last, cols].sum())
        v_ty = float(e.loc[ty, cols].sum()) if tgt is None else float(tgt)
        resid = RESIDUAL * a
        pre = a + (v_ty - a) * (years - last) / max(1, ty - last)
        slope = min(0.0, (v_ty - a) / max(1, ty - last))
        line = v_ty + slope * (years - ty)
        if r.sda_by is not None and cols == ["s1", "s2"]:
            # SDA rung: the sector pathway, not the near-term pace, sets the path after the target year
            yrs = [y for y in c.activity.index if y >= ty]
            vals = [_sda_s12(c, r.sda_by, y) for y in yrs]
            if len(yrs) > 1 and all(v is not None for v in vals):
                sl = min(0.0, (vals[-1] - vals[-2]) / (yrs[-1] - yrs[-2]))
                line = np.where(years <= yrs[-1], np.interp(years, yrs, vals), vals[-1] + sl * (years - yrs[-1]))
                slope = min(slope, sl) if sl < 0 else slope
        post = np.where(line > resid, line, 0.0) if slope < 0 else np.full(len(years), v_ty)
        y = np.where(years <= ty, pre, post)
        if tgt is None:   # planning round up to the target year
            fc = e[cols].sum(axis=1)
            y = np.where(years <= ty, fc.reindex(years).interpolate().ffill().to_numpy(), y)
        total += np.clip(y, 0, None)
    return pd.Series(total, index=years)


_BUDGET_CURVES: dict = {}


def _budget_curve(c: Company) -> tuple[np.ndarray, np.ndarray]:
    """Company budget (all scopes, IPCC AR6, 50 %) on a temperature grid, computed once per case."""
    key = (id(c), c.temperature_principle)
    if key not in _BUDGET_CURVES:
        grid = np.round(np.arange(1.2, 4.01, 0.05), 2)
        b = []
        for t in grid:
            try:
                b.append(allocate(c, c.temperature_principle, temperature=float(t), scopes="s123").budget_t)
            except ValueError:
                b.append(np.nan)
        _BUDGET_CURVES[key] = (grid, np.maximum.accumulate(np.nan_to_num(np.array(b), nan=0.0)))
    return _BUDGET_CURVES[key]


def _temp_budget(c: Company, r: Rung) -> float:
    """Budget reading: cumulative rung path 2026-2100 against the company's AR6 budget share
    under ``company.temperature_principle`` (default grandfathering)."""
    grid, b = _budget_curve(c)
    cum = float(rung_path(c, r).sum())
    if cum <= b[0]:
        return float(grid[0])
    if cum >= b[-1]:
        return float(grid[-1])
    return float(np.interp(cum, b, grid))


def _benchmark(c: Company) -> pd.DataFrame | None:
    t = data_lib.table("sector_benchmarks.csv")
    t = t[t["sector"] == c.sector]
    if t.empty or t["activity"].iloc[0] not in c.activity.columns:
        return None
    return t


def _temp_sector(c: Company, r: Rung) -> float:
    """Sector reading (TPI-type): plan intensity in the target year, scaled by the rung's scope 3
    target over the planning round on its boundary (the target's slack or cut is assumed to fall
    on use-phase intensity in proportion, ASSUMPTION), interpolated between the benchmarks."""
    t = _benchmark(c)
    if t is None:
        return np.nan
    ty = r.target_year
    act = c.activity[t["activity"].iloc[0]]
    plan_i = float(act.reindex(range(int(act.index.min()), int(act.index.max()) + 1)).interpolate().get(ty, act.iloc[-1]))
    ratio = 1.0
    if r.s3_target is not None and "s3_11" in r.s3_cover:
        f = float(c.emissions().loc[ty, r.s3_cover].sum())
        ratio = r.s3_target / f if f else 1.0
    i = plan_i * ratio
    yrs = [int(x) for x in t.columns if str(x).isdigit()]
    bench = sorted(((float(np.interp(ty, yrs, row[[str(y) for y in yrs]].astype(float))), float(row["temperature"]))
                    for _, row in t.iterrows()))
    xs, ts = [b[0] for b in bench], [b[1] for b in bench]
    if i <= xs[0]:
        return ts[0]
    if i >= xs[-1]:   # extrapolate beyond the least ambitious benchmark at the last slope, cap 4 C
        k = (ts[-1] - ts[-2]) / (xs[-1] - xs[-2]) if xs[-1] > xs[-2] else 0.0
        return float(min(4.0, ts[-1] + k * (i - xs[-1])))
    return float(np.interp(i, xs, ts))


def temperatures(c: Company, r: Rung) -> dict:
    """Implied temperature of a rung: sector benchmark where the case has one, else budget-based;
    the AR6 and budget readings are always reported alongside."""
    ts, tb, ta = _temp_sector(c, r), _temp_budget(c, r), _temp_ar6(c, r)
    main, basis = (ts, "sector") if np.isfinite(ts) else (tb, "budget")
    return {"implied_temp": main, "temp_basis": basis, "temp_sector": ts, "temp_budget": tb, "temp_ar6": ta}


def build_ladder(c: Company) -> pd.DataFrame:
    rows = []
    sbti = _sbti_rungs(c)
    alt_ty = c.target_year or (sbti[-1].target_year if sbti else c.last_actual_year + 5)
    ext = sbti + _alternative_rungs(c, alt_ty) + _policy_rungs(c, alt_ty)
    # one cost horizon for all rungs, so costs to different target years compare
    horizon = max([r.target_year for r in ext] + [alt_ty])
    own = _own_rung(c, alt_ty, horizon)
    rungs = ext + ([own] if own else [])
    e = c.emissions()
    last = c.last_actual_year
    for r in rungs:
        g12 = close_gap(c, ["s1", "s2"], r.s12_target, r.target_year, horizon)
        g3 = close_gap(c, r.s3_cover, r.s3_target, r.target_year, horizon) if r.s3_target is not None else None
        cost = g12.cost_eur + (g3.cost_eur if g3 else 0.0)
        fb = g12.fallback_eur + (g3.fallback_eur if g3 else 0.0)
        # a target at or above today's emissions in a scope group is already achieved
        met = r.family == "Alternative" and (
            r.s12_target >= float(e.loc[last, ["s1", "s2"]].sum())
            or (r.s3_target is not None and r.s3_target >= float(e.loc[last, r.s3_cover].sum())))
        used = [f"{n} ({s:.0%})" for n, s in g12.used + (g3.used if g3 else [])]
        rows.append({
            "family": r.family, "label": r.label, "rulebook": r.rulebook, "base_year": r.base_year,
            "target_year": r.target_year, "s12_target": r.s12_target, "s3_target": r.s3_target,
            "s3_cover": ",".join(x.replace("s3_", "") for x in r.s3_cover) if r.s3_target is not None else "",
            "gap_s12": g12.gap_t, "gap_s3": g3.gap_t if g3 else np.nan, "cost_eur": cost,
            "fallback_eur": fb, "fallback_share": fb / cost if cost and np.isfinite(cost) else 0.0,
            "net_zero_year": (r.nzy or c.net_zero_year) if r.family == "SBTi" else np.nan,
            **temperatures(c, r), "measures": "; ".join(used), "note": r.note, "already_met": met,
        })
    df = pd.DataFrame(rows)
    # identical SBTi targets (e.g. SDA replaces ACA for every V1.3.1 ambition level): keep one row
    key = df.apply(lambda r: f"{r['rulebook']}|{r['target_year']}|{r['s12_target']:.0f}|"
                             f"{'-' if pd.isna(r['s3_target']) else round(r['s3_target'])}", axis=1)
    dup = df["family"].eq("SBTi") & key.duplicated()
    for k in key[dup].unique():
        first = key[key.eq(k)].index[0]
        df.loc[first, "note"] = "; ".join(x for x in (df.loc[first, "note"],
                                                       "same target for all ambition levels of this rulebook") if x)
    df = df[~dup]
    s = df[df["family"] == "SBTi"].sort_values(["implied_temp", "cost_eur"])
    sbti_floor = s["implied_temp"].max() if not s.empty else -np.inf
    alt = df[df["family"] == "Alternative"]
    achieved = alt[alt["already_met"]]
    alt = alt[~alt["already_met"]]
    a = alt[alt["implied_temp"] > sbti_floor + 1e-9]
    dropped = alt[alt["implied_temp"] <= sbti_floor + 1e-9]
    a = a.sort_values(["implied_temp", "cost_eur"])
    df = pd.concat([s, a, df[df["family"] == "Own"]], ignore_index=True)
    limit = c.max_additional_cost_eur
    df["within_limit"] = df["cost_eur"] <= limit * (1 + 1e-6) + 1.0 if limit is not None else np.isfinite(df["cost_eur"])
    df = df.drop(columns="already_met")
    df.attrs["limit"] = limit
    df.attrs["horizon"] = horizon
    df.attrs["already_met"] = [f"{r['label']} (S1+2 {r['s12_target'] / 1e3:,.0f} kt vs {last} "
                               f"{float(e.loc[last, ['s1', 's2']].sum()) / 1e3:,.0f} kt)"
                               for _, r in achieved.iterrows()]
    df.attrs["dropped"] = [f"{r['label']} ({r['implied_temp']:.2f} °C)" for _, r in dropped.iterrows()]
    return df


def recommend(c: Company, ladder: pd.DataFrame) -> dict:
    """First rung within the cost limit, plus what the full limit buys and the plan alone."""
    ok = ladder[ladder["within_limit"]]
    pick = ok.iloc[0] if not ok.empty else None
    first_sbti = ladder[ladder["family"] == "SBTi"]
    redirected = pick is not None and pick["family"] != "SBTi"
    # plan only and full budget, on the S1+2 + all S3 boundary at the alternative target year
    ty = int(ladder["target_year"].iloc[-1])
    cats = c.s3_cols_present()
    e = c.emissions()
    f12, f3 = float(e.loc[ty, ["s1", "s2"]].sum()), float(e.loc[ty, cats].sum())
    plan = Rung("Own", "planning round", "plan", c.last_actual_year, ty, f12, f3 if cats else None, cats)
    out = {"pick": pick, "redirected": redirected, "sbti_reachable": not first_sbti[first_sbti["within_limit"]].empty,
           "plan_temp": temperatures(c, plan)["implied_temp"], "target_year": ty}
    if c.max_additional_cost_eur is not None:
        own = ladder[ladder["family"] == "Own"]
        ab, spent = max_abatement(c, ["s1", "s2"] + cats, ty, c.max_additional_cost_eur,
                                  horizon=ladder.attrs.get("horizon"))
        out.update(limit_temp=float(own["implied_temp"].iloc[0]) if not own.empty else np.nan,
                   limit_abatement=min(ab, f12 + f3), limit_spent=spent)
    return out
