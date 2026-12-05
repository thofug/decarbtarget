"""Figures for the CLI run.

Colour scheme: the dissertation palette also used in the ``sipd`` repository (navy and blue-grey
for the company's own emissions and SBTi targets, crimson and plum for targets outside SBTi,
yellow for the use stage and for the company's own target). Roles stay the same in every figure:

    NAVY        actual and planned emissions, SBTi targets (shades for lower ambition)
    CRIMSON     alternative targets outside SBTi (shades for lower ambition)
    YELLOW      own target; use-phase emissions and measures
    BLUE-GREY   upstream (supply chain) emissions and measures
    black dash  limits and thresholds (cost limit, fallback price)
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import Patch

from . import data_lib
from .alignment import plan_series
from .budgets import allocate
from .costs import mac_table, max_abatement
from .inputs import Company, S3_CATS

# ---- dissertation palette (same hex values as sipd.figures) --------------------------------
NAVY = "#0e2b38"
SLATE = "#355862"
CRIMSON = "#bd213f"
RED = "#ae3242"
PLUM = "#552c3c"
YELLOW = "#f5c243"
USE_2 = "#f5b42b"
LIGHT = "#e8eaed"
GRID = "#d9d9d9"
GREY = "#7d93a0"
ACTIVE = ["#0e2b38", "#3d5761", "#7d93a0", "#a9b7bf", "#c6ced3"]     # SBTi, most ambitious first
PASSIVE = ["#7a1329", "#bd213f", "#d85e75", "#552c3c", "#8e5a6b", "#c48a97", "#e3b3bd"]
SUPPLY_SHADES = ["#002a39", "#355862", "#7f959b", "#899da3", "#8ba0a5", "#c6ced3", "#edeef0"]
AR6_COL = ["#0e2b38", "#355862", "#7d93a0", "#c0cacc", "#f5c243", "#d85e75", "#bd213f", "#7a1329"]
SERIES = [NAVY, CRIMSON, YELLOW, PLUM, "#7d93a0", "#d85e75", SLATE, "#c6ced3"]
FAMILY = {"SBTi": (NAVY, "o"), "Alternative": (CRIMSON, "s"), "Own": (YELLOW, "D")}

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Arial", "Liberation Sans", "DejaVu Sans"],
    "font.size": 8,
    "axes.edgecolor": "#000000",
    "axes.linewidth": 0.6,
    "xtick.major.width": 0.6,
    "ytick.major.width": 0.6,
    "legend.frameon": False,
    "mathtext.default": "regular",
})


def _unit(values) -> tuple[float, str]:
    m = np.nanmax(np.abs(np.asarray(values, dtype=float))) if len(values) else 0
    return (1e6, "Mt CO$_2$e") if m >= 5e6 else (1e3, "kt CO$_2$e")


def _clean(ax, title: str, ylabel: str, grid: str = "y"):
    ax.set_title(title, loc="left", fontsize=9, fontweight="bold")
    ax.set_ylabel(ylabel)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    if grid:
        ax.grid(axis=grid, color=GRID, lw=0.6)
        ax.set_axisbelow(True)


def _save(fig, path: Path) -> None:
    fig.savefig(path, dpi=200, bbox_inches="tight")
    plt.close(fig)


def _scope_colour(cols: list[str]) -> str:
    if cols == ["s1"]:
        return NAVY
    if cols == ["s2"]:
        return SLATE
    if set(cols) <= {"s3_11", "s3_10", "s3_13"}:
        return USE_2
    if set(cols) <= {"s3_4", "s3_9"}:
        return "#c6ced3"
    if set(cols) <= {"s3_12"}:
        return "#c0d1d4"
    return "#7f959b"


# ---- Module 2 ------------------------------------------------------------------------------
def timing_figure(c: Company, res: dict, path: Path) -> None:
    e = c.emissions()
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.8))
    for ax, g in zip(axes, ("S1+2", "S3")):
        if g not in res:
            ax.set_visible(False)
            continue
        cover0 = ["s1", "s2"] if g == "S1+2" else c.s3_cols_present()
        k, unit = _unit(e[cover0].sum(axis=1))
        for i, (key, lab) in enumerate((("best_gap", "smallest gap"), ("best_cum", "smallest overshoot"),
                                        ("best_ambition", "most ambitious met"))):
            v = res[g].get(key)
            if v is None:
                continue
            cover = ([f"s3_{x}" for x in str(v["coverage"]).split(",") if x] if g == "S3" else ["s1", "s2"])
            s = e[cover].sum(axis=1) / k
            col = ACTIVE[i]
            if g == "S3" or i == 0:
                hist, fc = s[s.index <= c.last_actual_year], s[s.index >= c.last_actual_year]
                ax.plot(hist.index, hist.values, color=col, lw=1.2)
                ax.plot(fc.index, fc.values, color=col, lw=1.2, ls="--")
            ax.plot([v["base_year"], v["target_year"]], [v["e_base"] / k, v["target"] / k], color=CRIMSON if i == 0
                    else (PLUM if i == 1 else YELLOW), lw=1.8, marker="o", ms=4,
                    label=f"{lab}: {v['rulebook']} BY{v['base_year']}-TY{v['target_year']}"
                          + (f", cats {v['coverage']}" if g == "S3" else ""))
        ax.plot([], [], color=NAVY, lw=1.2, label="actual (solid), forecast incl. events (dashed)")
        _clean(ax, f"{g}: target options vs forecast", unit)
        ax.legend(fontsize=7)
    fig.tight_layout()
    _save(fig, path)


# ---- Module 3 ------------------------------------------------------------------------------
def budget_figure(c: Company, principles: list[str], path: Path, **kw) -> None:
    fig, ax = plt.subplots(figsize=(7.5, 3.8))
    plan = plan_series(c, kw.get("scopes", "s12"), "trend")
    k, unit = _unit(plan)
    ax.plot(plan.index, plan.values / k, color=NAVY, lw=2, label="planning round (trend tail)")
    for i, p in enumerate(principles):
        try:
            r = allocate(c, p, **kw)
        except ValueError:
            continue
        ax.plot(r.pathway.index, r.pathway.values / k, color=SERIES[(i + 1) % len(SERIES)], lw=1.3, label=p)
    ax.set_xlim(2025, 2060)
    _clean(ax, f"Budget-consistent pathways, {kw.get('temperature', 1.5)} °C", f"{unit} per year")
    ax.legend(fontsize=7, ncol=2)
    fig.tight_layout()
    _save(fig, path)


# ---- Module 4 ------------------------------------------------------------------------------
def alignment_figure(c: Company, path: Path, scopes: str = "s12", tail: str = "trend") -> None:
    cat = data_lib.table("ar6_categories.csv")
    e = c.emissions()
    s = e["s1"] + e["s2"] + (e[S3_CATS].sum(axis=1) if scopes == "s123" else 0)
    ref_year = 2019 if 2019 in s.index else int(s.index.min())
    ref = s[ref_year]
    plan = plan_series(c, scopes, tail)
    k, unit = _unit(s)
    fig, ax = plt.subplots(figsize=(7.5, 3.8))
    years = [ref_year, 2030, 2040, 2050]
    for i, (_, r) in enumerate(cat.iterrows()):
        vals = [1.0, 1 - r["red_2030"], 1 - r["red_2040"], 1 - r["red_2050"]]
        ax.plot(years, np.array(vals) * ref / k, color=AR6_COL[i], lw=1,
                label=f"{r['category']} ({r['peak_warming']} °C)")
    hist = s[s.index <= c.last_actual_year]
    ax.plot(hist.index, hist.values / k, color="black", lw=2, label="actual")
    ax.plot(plan.index, plan.values / k, color="black", lw=2, ls="--", label="plan + tail")
    ax.set_xlim(ref_year - 1, 2051)
    _clean(ax, "Planning round vs AR6 category medians (scaled to the company's reference year)", unit)
    ax.legend(fontsize=7, ncol=2)
    fig.tight_layout()
    _save(fig, path)


# ---- Step 0: ladder and MAC ----------------------------------------------------------------
def _short(label: str) -> str:
    for a, b in (("SBTi ", ""), ("IPCC AR6 ", "AR6 "), (" all scopes", ""), ("Carbon budget ", "Budget "),
                 ("Own target: planning round + full cost limit", "Own target (full cost limit)"),
                 (" (scope 3 well-below 2 °C)", " (S3 WB2C)"), ("sector pathway ", "")):
        label = label.replace(a, b)
    return label[:46]


def ladder_figure(ladder: pd.DataFrame, path: Path, rec: dict | None = None) -> None:
    """Ambition (implied temperature) against additional cost; cost limit dashed; pick ringed."""
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    limit = ladder.attrs.get("limit")
    finite = ladder["cost_eur"].replace(np.inf, np.nan)
    top = max(np.nanmax(finite) if finite.notna().any() else 1.0, limit or 0) * 1.12 or 1.0
    k, unit = (1e9, "bn EUR") if top >= 2e9 else (1e6, "m EUR")
    placed: list = []                  # label anchors already drawn: stack labels of nearby points
    span_t = max(np.ptp(ladder["implied_temp"].dropna()), 0.1)
    for z, (fam, (colour, marker)) in enumerate(FAMILY.items()):
        d = ladder[ladder["family"] == fam]
        if d.empty:
            continue
        cost = d["cost_eur"].replace(np.inf, top) / k
        ax.scatter(d["implied_temp"], cost, color=colour, marker=marker, s=34, zorder=3.9 - 0.3 * z,
                   edgecolor="white", lw=0.5, label={"SBTi": "SBTi target", "Alternative": "alternative (non-SBTi)",
                                                     "Own": "own target"}[fam])
        for (i, r), y in zip(d.iterrows(), cost):
            t = r["implied_temp"]
            n = sum(abs(t - pt) < 0.03 * span_t and abs(y - py) < 0.04 * top / k for pt, py in placed)
            placed.append((t, y))
            ax.annotate(str(i + 1), (r["implied_temp"], y), fontsize=6.5, color="#333333",
                        xytext=(4, 3 + 7 * n), textcoords="offset points")
    if rec and rec.get("pick") is not None:
        p = rec["pick"]
        ax.scatter([p["implied_temp"]], [min(p["cost_eur"], top) / k], s=150, facecolor="none",
                   edgecolor="black", lw=1.0, zorder=4, label="recommended")
    if limit is not None:
        ax.axhline(limit / k, color="black", ls="--", lw=0.8)
        ax.annotate("cost limit", (1, limit / k), xycoords=("axes fraction", "data"), ha="right",
                    va="bottom", fontsize=7)
    ax.set_ylim(bottom=0)
    _clean(ax, "Target ladder: ambition against additional cost (numbers = rows of the ladder table)",
           f"Additional cost to target year ({unit}, discounted)")
    ax.set_xlabel("Implied temperature (°C; sector benchmark where available, else budget-based)")
    ax.legend(fontsize=7, loc="upper right", bbox_to_anchor=(1, 0.93))
    fig.tight_layout()
    _save(fig, path)


def mac_figure(c: Company, ladder: pd.DataFrame, path: Path) -> pd.DataFrame:
    """Marginal abatement cost curve in the target year of the alternatives.

    Bar width = net abatement in the target year (side effects on all scopes deducted), height =
    cost per net tonne. Dashed line = fallback price. Vertical lines = total gap (S1+2 plus S3) of
    each SBTi rung; the yellow line = abatement the cost limit buys."""
    ty = int(ladder["target_year"].iloc[-1])
    rows = pd.DataFrame(mac_table(c, ty))
    fig, ax = plt.subplots(figsize=(10, 4.4))
    if rows.empty:
        ax.text(0.5, 0.5, "no additional measures in the case file", ha="center", transform=ax.transAxes)
        _save(fig, path)
        return rows
    k, unit = _unit(rows["net_abatement_t"].cumsum())
    x = 0.0
    cols_by_name = {m.name: m.columns for m in c.measures}
    for i, r in rows.iterrows():
        w = r["net_abatement_t"] / k
        h = min(r["cost_eur_per_net_t"], 2000)
        ax.bar(x, h, width=w, align="edge", color=_scope_colour(cols_by_name[r["measure"]]),
               edgecolor="white", lw=0.8)
        ax.text(x + w / 2, h, f"M{i + 1}", ha="center", va="bottom", fontsize=6.5, color="#333333")
        x += w
    key = "\n".join(f"M{i + 1}  {r['measure'][:52]}  {r['cost_eur_per_net_t']:.0f} €/t, "
                    f"{r['net_abatement_t'] / k:,.2g} {unit.split()[0]}" for i, r in rows.iterrows())
    ax.text(1.02, 1.0, key, transform=ax.transAxes, fontsize=6.3, va="top", ha="left", linespacing=1.5)
    ymax = max(rows["cost_eur_per_net_t"].replace(np.inf, np.nan).max(), c.fallback_cost_eur_per_t or 0) * 1.5
    if c.fallback_cost_eur_per_t:
        ax.axhline(c.fallback_cost_eur_per_t, color="black", ls="--", lw=0.8)
        ax.annotate(f"fallback {c.fallback_cost_eur_per_t:.0f} €/t", (1, c.fallback_cost_eur_per_t),
                    xycoords=("axes fraction", "data"), ha="right", va="bottom", fontsize=7)
    s = ladder[ladder["family"] == "SBTi"]
    xmax = x
    for i, r in s.iterrows():
        gap = max(r["gap_s12"], 0) + (max(r["gap_s3"], 0) if pd.notna(r["gap_s3"]) else 0)
        if gap <= 0:
            continue
        xmax = max(xmax, gap / k)
        ax.axvline(gap / k, color=NAVY, ls=":", lw=0.9)
        ax.text(gap / k, ymax * 0.99, f" #{i + 1} ({int(r['target_year'])})", fontsize=6.5, color=NAVY,
                va="top", ha="left", rotation=90)
    if c.max_additional_cost_eur is not None:
        cols = ["s1", "s2"] + c.s3_cols_present()
        ab, _ = max_abatement(c, cols, ty, c.max_additional_cost_eur, horizon=ladder.attrs.get("horizon"))
        ax.axvline(ab / k, color=YELLOW, lw=1.6)
        ax.text(ab / k, ymax * 0.55, f" cost limit buys {ab / k:,.1f} {unit.split()[0]}", fontsize=6.5,
                color="#7a5b00", rotation=90, va="center")
        xmax = max(xmax, ab / k)
    ax.set_xlim(0, xmax * 1.05)
    ax.set_ylim(0, ymax)
    handles = [Patch(color=NAVY, label="scope 1"), Patch(color=SLATE, label="scope 2"),
               Patch(color="#7f959b", label="scope 3 upstream"), Patch(color="#c6ced3", label="logistics"),
               Patch(color=USE_2, label="use phase")]
    ax.legend(handles=handles, fontsize=7, loc="upper center", bbox_to_anchor=(0.5, -0.13), ncol=5)
    _clean(ax, f"Marginal abatement cost curve, additional measures, {ty} (dotted: total gap of SBTi rung #)",
           "EUR per net t CO$_2$e")
    ax.set_xlabel(f"Net abatement in {ty} ({unit}), cumulative")
    fig.tight_layout()
    _save(fig, path)
    return rows
