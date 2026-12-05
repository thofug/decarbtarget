"""Markdown reports for the four modules."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .inputs import Company
from .methods import Assessment


def _num(x, unit: str = "tCO2e") -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "-"
    if unit == "tCO2e":
        return f"{x / 1e3:,.0f} kt" if abs(x) >= 1e3 else f"{x:,.0f} t"
    if "share" in unit:
        return f"{x:.0%}"
    return f"{x:.4g}"


def _pct(x) -> str:
    return "-" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.1%}"


def assessment_md(c: Company, a: Assessment) -> str:
    out = [f"## Module 1: SBTi method selection ({a.rulebook})", ""]
    if a.category:
        out.append(f"Company category: **{a.category}**")
    out += [f"Base year {a.base_year}, most recent year {a.most_recent_year}, target year {a.target_year}.", ""]
    if a.options:
        out += ["| Block | Method | Status | Base | Target | Reduction | Rate p.a. | Coverage | Source |",
                "|---|---|---|---|---|---|---|---|---|"]
        for o in a.options:
            cov = ",".join(x.replace("s3_", "") for x in o.coverage)
            out.append(f"| {o.block} | {o.method} | {o.status} | {_num(o.base_value, o.unit)} | "
                       f"{_num(o.target_value, o.unit)} | {_pct(o.reduction)} | {_pct(o.larr)} | {cov} | "
                       f"{o.criterion} |")
        out.append("")
        notes = [f"- {o.block} {o.method}: {o.note} (unit: {o.unit})" for o in a.options if o.note]
        if notes:
            out += ["Notes:", *notes, ""]
    if a.checks:
        out += ["Rule checks:", *[f"- [{'x' if ok else ' '}] {r}: {d}" for r, ok, d in a.checks], ""]
    if a.warnings:
        out += ["Flags:", *[f"- {w}" for w in a.warnings], ""]
    return "\n".join(out)


def timing_md(res: dict) -> str:
    out = ["## Module 2: base year, target year and boundary", "",
           "Objectives, normalised by base year emissions: gap in the target year (forecast minus "
           "target), average yearly overshoot of the linear target path, and the annual reduction rate "
           "the forecast delivers. Candidates with validation risks are listed but not picked.", ""]
    cols = ["rulebook", "submission", "base_year", "mry", "target_year", "required_red", "achieved_red",
            "achieved_larr", "gap_pct", "cum_gap_pct", "coverage", "risk", "info"]
    labels = {"best_gap": "Smallest gap in target year", "best_cum": "Smallest cumulative overshoot",
              "best_ambition": "Most ambitious target the plan meets"}
    for g in ("S1+2", "S3"):
        if g not in res:
            continue
        r = res[g]
        out += [f"### {g}", "", "| Objective | Rulebook | Submit | BY | MRY | TY | Required | Forecast | "
                "Rate p.a. | Gap | Overshoot p.a. | S3 cats | Risk |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for k, lab in labels.items():
            v = r.get(k)
            if v is None:
                out.append(f"| {lab} | no candidate meets the minimum | | | | | | | | | | | |")
                continue
            out.append(f"| {lab} | {v['rulebook']} | {v['submission']} | {v['base_year']} | {v['mry']} | "
                       f"{v['target_year']} | {_pct(v['required_red'])} | {_pct(v['achieved_red'])} | "
                       f"{_pct(v['achieved_larr'])} | {_pct(v['gap_pct'])} | {_pct(v['cum_gap_pct'])} | "
                       f"{v['coverage']} | {v['risk'] or '-'} |")
        p = r["pareto"][cols]
        out += ["", f"Pareto set: {len(p)} of {len(r['table'])} candidates (full table in the CSV output).", ""]
    return "\n".join(out)


def budgets_md(df: pd.DataFrame, temperature: float, likelihood: float, source: str, scopes: str) -> str:
    out = ["## Module 3: carbon budget allocation", "",
           f"{temperature} °C, {likelihood:.0%} likelihood, {source}, scopes {scopes}.", "",
           "| Principle | Share of world budget | Company budget | Years at current level | "
           "Reduction 2030 | Reduction 2035 | Zero year |", "|---|---|---|---|---|---|---|"]
    for _, r in df.iterrows():
        if "error" in r and isinstance(r.get("error"), str):
            out.append(f"| {r['principle']} | {r['error']} | | | | | |")
            continue
        out.append(f"| {r['principle']} | {r['share']:.2e} | {_num(r['budget_t'])} | {r['years_at_current']:.1f} | "
                   f"{_pct(r['red_2030'])} | {_pct(r['red_2035'])} | "
                   f"{'-' if pd.isna(r['zero_year']) else int(r['zero_year'])} |")
    if "notes" in df:
        out += ["", "Notes per principle:"]
        out += [f"- {r['principle']}: {r['notes']}" for _, r in df.iterrows()
                if isinstance(r.get("notes"), str) and r["notes"]]
    return "\n".join(out) + "\n"


def alignment_md(df: pd.DataFrame) -> str:
    out = ["## Module 4: temperature alignment of the planning round", "",
           f"Scopes {df.attrs.get('scopes')}, tail after plan horizon: {df.attrs.get('tail')}.", "",
           "| Method | Source | °C | Detail |", "|---|---|---|---|"]
    for _, r in df.iterrows():
        t = "-" if pd.isna(r["temperature"]) else f"{r['temperature']:.2f}"
        out.append(f"| {r['method']} | {r['source']} | {t} | {r['detail']} |")
    ok = df["temperature"].dropna()
    if not ok.empty:
        out += ["", f"Range across methods: {ok.min():.1f} to {ok.max():.1f} °C, median {ok.median():.1f} °C."]
    return "\n".join(out) + "\n"


def _eur(x) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "-"
    if not np.isfinite(x):
        return "not closable"
    return f"{x / 1e6:,.1f} m EUR"


def ladder_md(c: Company, ladder: pd.DataFrame, rec: dict) -> str:
    limit = ladder.attrs.get("limit")
    out = ["## Step 0: target ladder under the cost limit", ""]
    out.append(f"Cost limit for measures beyond the planning round: **{_eur(limit) if limit is not None else 'none set'}** "
               f"(cumulative to {ladder.attrs.get('horizon', 'the target year')}, the latest target year on the ladder, "
               f"discounted at {c.discount_rate:.0%} to {c.submission_year}; rungs with an earlier target year keep "
               "paying for their measures until then).")
    if c.fallback_cost_eur_per_t is None:
        out.append("\n*Warning:* no fallback price set, so any gap the listed measures cannot close counts as "
                   "not closable. Set `cost.fallback_eur_per_t` (e.g. an internal carbon price).")
    pick = rec["pick"]
    if pick is None:
        out.append("\n**No rung fits the cost limit.** Raise the limit, add measures, or accept the planning "
                   "round as it stands (see the temperature below).")
    elif rec["redirected"]:
        out.append(f"\n**No SBTi target fits the cost limit.** Recommended alternative: **{pick['label']}** "
                   f"(target year {pick['target_year']}, implied {pick['implied_temp']:.2f} °C, "
                   f"additional cost {_eur(pick['cost_eur'])}). This target is not SBTi-validatable.")
    else:
        out.append(f"\nRecommended: **{pick['label']}** ({pick['rulebook']}, base year {pick['base_year']}, "
                   f"target year {pick['target_year']}, implied {pick['implied_temp']:.2f} °C, "
                   f"additional cost {_eur(pick['cost_eur'])}).")
    out.append(f"\nPlanning round without additional measures: implied {rec['plan_temp']:.2f} °C "
               f"(all scopes, {rec['target_year']}).")
    if "limit_temp" in rec:
        out.append(f"Full cost limit spent on the cheapest measures: {rec['limit_abatement'] / 1e3:,.0f} kt abated in "
                   f"{rec['target_year']}, implied {rec['limit_temp']:.2f} °C.")
    out += ["", "| # | Family | Target | Rulebook | BY | TY | S1+2 target | S3 target | S3 cover | Gap S1+2 | Gap S3 | "
            "Add. cost | of which fallback | NZ year | Implied °C | AR6 °C | Budget °C | Within limit |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for i, r in ladder.iterrows():
        s3t = None if r["s3_target"] is None or pd.isna(r["s3_target"]) else r["s3_target"]
        out.append(f"| {i + 1} | {r['family']} | {r['label']} | {r['rulebook']} | {r['base_year']} | {r['target_year']} | "
                   f"{_num(r['s12_target'])} | {_num(s3t)} | {r['s3_cover'] or '-'} | {_num(r['gap_s12'])} | "
                   f"{_num(r['gap_s3'])} | {_eur(r['cost_eur'])} | {r['fallback_share']:.0%} | "
                   f"{'-' if pd.isna(r['net_zero_year']) else int(r['net_zero_year'])} | "
                   f"{r['implied_temp']:.2f} ({r['temp_basis']}) | "
                   f"{r['temp_ar6']:.2f} | {r['temp_budget']:.2f} | "
                   f"{'yes' if r['within_limit'] else 'no'} |")
    out += ["", "Negative gaps mean the planning round already beats the target. Measures used by each rung:", ""]
    out += [f"- {i + 1}. {r['label']}: {r['measures']}" for i, r in ladder.iterrows() if r["measures"]]
    notes = [f"- {i + 1}. {r['label']}: {r['note']}" for i, r in ladder.iterrows()
             if r["family"] == "SBTi" and r["note"]]
    if notes:
        out += ["", "Notes:", ""] + notes
    if ladder.attrs.get("dropped"):
        out += ["", "Alternatives at least as ambitious as the SBTi minimum (not used as fallbacks): "
                + "; ".join(ladder.attrs["dropped"]) + "."]
    if ladder.attrs.get("already_met"):
        out += ["", "Alternatives already achieved (target at or above today's emissions in a scope group; not "
                "credible as a target and never recommended): " + "; ".join(ladder.attrs["already_met"]) + "."]
    if (ladder["fallback_share"] > 0.5).any():
        out += ["", "*Note:* where the fallback share exceeds 50 %, the rung's cost depends mainly on the fallback "
                f"price ({c.fallback_cost_eur_per_t:,.0f} EUR/t), not on the listed measures."]
    out += ["", "Implied temperature (used for ranking): the sector benchmark reading where the case has one "
            "(TPI-type intensity benchmarks, e.g. new-vehicle gCO2/km for automakers), otherwise the budget "
            "reading. Budget reading: the rung's all-scope path 2026-2100 (every rung continues its own pace "
            "after the target year down to a 10 % residual, then net zero; net-zero pledges do not count as a pathway) against the company's IPCC AR6 budget share under "
            f"{c.temperature_principle}. AR6 reading: reduction vs 2019 in the target year against AR6 category "
            "medians; it compresses near 1.5 °C and is shown for comparison only. None of these is an SBTi or "
            "CDP rating.", ""]
    return "\n".join(out)
