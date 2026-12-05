"""Figures for the CLI run: target paths vs forecast, budget pathways, plan vs AR6 categories."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from . import data_lib
from .alignment import plan_series
from .budgets import allocate
from .inputs import Company, S3_CATS

GREY, DARK = "#8c8c8c", "#222222"
PALETTE = ["#1f4e79", "#c55a11", "#548235", "#7030a0", "#bf9000", "#2e75b6", "#a5a5a5", "#843c0c"]


def _style(ax, title, ylabel):
    ax.set_title(title, loc="left", fontsize=11)
    ax.set_ylabel(ylabel)
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#e5e5e5", lw=0.8)


def timing_figure(c: Company, res: dict, path: Path) -> None:
    e = c.emissions()
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2))
    for ax, g in zip(axes, ("S1+2", "S3")):
        if g not in res:
            ax.set_visible(False)
            continue
        for i, (k, lab) in enumerate((("best_gap", "smallest gap"), ("best_cum", "smallest overshoot"),
                                      ("best_ambition", "most ambitious met"))):
            v = res[g].get(k)
            if v is None:
                continue
            cover = ([f"s3_{x}" for x in str(v["coverage"]).split(",") if x] if g == "S3"
                     else ["s1", "s2"])
            s = e[cover].sum(axis=1) / 1e3
            col = PALETTE[i]
            if g == "S3" or i == 0:
                hist = s[s.index <= c.last_actual_year]
                fc = s[s.index >= c.last_actual_year]
                ax.plot(hist.index, hist.values, color=col if g == "S3" else DARK, lw=1.2, alpha=0.8)
                ax.plot(fc.index, fc.values, color=col if g == "S3" else DARK, lw=1.2, ls="--", alpha=0.8)
            ax.plot([v["base_year"], v["target_year"]], [v["e_base"] / 1e3, v["target"] / 1e3], color=col,
                    lw=2, marker="o",
                    label=f"{lab}: {v['rulebook']} BY{v['base_year']}-TY{v['target_year']}"
                          + (f", cats {v['coverage']}" if g == "S3" else ""))
        ax.plot([], [], color=GREY, lw=1.2, label="actual (solid) / forecast incl. events (dashed)")
        _style(ax, f"{g}: target options vs forecast", "kt CO2e")
        ax.legend(frameon=False, fontsize=7.5)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def budget_figure(c: Company, principles: list[str], path: Path, **kw) -> None:
    fig, ax = plt.subplots(figsize=(8, 4.2))
    plan = plan_series(c, kw.get("scopes", "s12"), "trend")
    ax.plot(plan.index, plan.values / 1e3, color=DARK, lw=2, label="plan (trend tail)")
    for i, p in enumerate(principles):
        try:
            r = allocate(c, p, **kw)
        except ValueError:
            continue
        ax.plot(r.pathway.index, r.pathway.values / 1e3, color=PALETTE[i % len(PALETTE)], lw=1.4, label=p)
    ax.set_xlim(2025, 2060)
    _style(ax, f"Budget-consistent pathways, {kw.get('temperature', 1.5)} °C", "kt CO2e per year")
    ax.legend(frameon=False, fontsize=7.5, ncol=2)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def alignment_figure(c: Company, path: Path, scopes: str = "s12", tail: str = "trend") -> None:
    cat = data_lib.table("ar6_categories.csv")
    e = c.emissions()
    s = e["s1"] + e["s2"] + (e[S3_CATS].sum(axis=1) if scopes == "s123" else 0)
    ref_year = 2019 if 2019 in s.index else int(s.index.min())
    ref = s[ref_year]
    plan = plan_series(c, scopes, tail)
    fig, ax = plt.subplots(figsize=(8, 4.2))
    years = [ref_year, 2030, 2040, 2050]
    for i, (_, r) in enumerate(cat.iterrows()):
        vals = [1.0, 1 - r["red_2030"], 1 - r["red_2040"], 1 - r["red_2050"]]
        ax.plot(years, np.array(vals) * ref / 1e3, color=plt.cm.plasma(i / 8.5), lw=1,
                label=f"{r['category']} ({r['peak_warming']} °C)")
    hist = s[s.index <= c.last_actual_year]
    ax.plot(hist.index, hist.values / 1e3, color=DARK, lw=2, label="actual")
    ax.plot(plan.index, plan.values / 1e3, color=DARK, lw=2, ls="--", label="plan + tail")
    ax.set_xlim(ref_year - 1, 2051)
    _style(ax, "Planning round vs AR6 category medians (scaled to company reference year)", "kt CO2e")
    ax.legend(frameon=False, fontsize=7, ncol=2)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
