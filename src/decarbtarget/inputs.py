"""Company input: loading, validation and emission series helpers.

Input file format: see ``docs/input_spec.md`` and ``examples/``.
Emission columns (tCO2e): ``s1``, ``s2`` (location-based), ``s3_1`` ... ``s3_15``,
optional ``flag`` (FLAG part of s1+s3, used only for the FLAG trigger).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from . import data_lib

S3_CATS = [f"s3_{i}" for i in range(1, 16)]
EMISSION_COLS = ["s1", "s2", *S3_CATS, "flag"]


@dataclass
class Event:
    """A known future change to the emission forecast (regulation, product shift, M&A).

    change       relative change, e.g. -0.30 for a 30 % drop once fully effective
    kind         "step" (full effect in ``year``) or "ramp" (linear over ``ramp_years``)
    columns      emission columns affected, e.g. ["s3_11"] or ["s1", "s2"]
    structural   True for boundary changes (M&A, divestment): triggers base year recalculation
    in_forecast  True if the forecast already contains the effect (then it is only reported)
    """

    name: str
    year: int
    change: float
    columns: list[str]
    kind: str = "step"
    ramp_years: int = 1
    structural: bool = False
    in_forecast: bool = False

    def factor(self, year: int) -> float:
        if self.in_forecast or year < self.year:
            return 1.0
        if self.kind == "ramp":
            frac = min(1.0, (year - self.year + 1) / max(1, self.ramp_years))
        else:
            frac = 1.0
        return 1.0 + self.change * frac


@dataclass
class Measure:
    """An additional abatement measure beyond the planning round (MAC curve entry).

    abatement_t      tCO2e per year once fully effective
    cost_eur_per_t   specific abatement cost (levelised, EUR per tCO2e)
    side_effects     emissions the measure adds or removes elsewhere, in t per t abated, by
                     column, e.g. {"s3_1": 0.25} for a faster BEV ramp that raises supply chain
                     emissions. Positive = increase. Netted within the scope group of the gap.
    """

    name: str
    columns: list[str]
    start_year: int
    abatement_t: float
    cost_eur_per_t: float
    ramp_years: int = 1
    side_effects: dict = field(default_factory=dict)

    def net_share(self, cols: list[str]) -> float:
        """Net abatement per t gross abatement, for a gap measured over ``cols``."""
        return 1.0 - sum(v for k, v in self.side_effects.items() if k in cols)

    def abatement(self, year: int) -> float:
        if year < self.start_year:
            return 0.0
        return self.abatement_t * min(1.0, (year - self.start_year + 1) / max(1, self.ramp_years))


@dataclass
class Company:
    name: str
    sector: str
    submission_year: int
    history: pd.DataFrame
    forecast: pd.DataFrame = field(default_factory=pd.DataFrame)
    activity: pd.DataFrame = field(default_factory=pd.DataFrame)
    events: list[Event] = field(default_factory=list)
    country_income: str = "high"            # "high" or "other" (World Bank income group)
    region: str = "World"
    turnover_eur: float | None = None
    fte: float | None = None
    balance_sheet_eur: float | None = None
    net_zero_year: int = 2050
    base_year: int | None = None            # preferred base year (V1.3.1); None = optimise / MRY
    target_year: int | None = None
    first_cycle: bool = True                # first validation under V2 (shorter cycle allowed)
    submission_years: list[int] = field(default_factory=list)  # Module 2 search space
    lce_share: float | None = None          # share of low-carbon electricity, most recent year
    electricity_growth: float | None = None # projected average annual growth over the cycle
    fossil_fuel_revenue_share: float = 0.0
    sda_activity: str | None = None         # activity column for sector intensity (e.g. "production")
    value_added_column: str = "value_added_usd"
    measures: list[Measure] = field(default_factory=list)
    max_additional_cost_eur: float | None = None   # cumulative over the target period
    discount_rate: float = 0.0
    fallback_cost_eur_per_t: float | None = None   # for gaps no listed measure closes
    sales_regions: dict = field(default_factory=dict)  # share of sales per region (national pledges)
    temperature_principle: str = "grandfathering"      # allocation principle for budget temperatures

    # ------------------------------------------------------------------ series
    def emissions(self, apply_events: bool = True) -> pd.DataFrame:
        """History plus forecast (history wins on overlap), events applied to forecast years."""
        fc = self.forecast.copy()
        if apply_events and not fc.empty:
            for ev in self.events:
                cols = [c for c in ev.columns if c in fc.columns]
                for y in fc.index:
                    fc.loc[y, cols] = fc.loc[y, cols] * ev.factor(int(y))
        hist_years = set(self.history.index)
        fc = fc.loc[[y for y in fc.index if y not in hist_years]]
        df = pd.concat([self.history, fc]).sort_index()
        return df.reindex(columns=EMISSION_COLS).fillna(0.0)

    @property
    def last_actual_year(self) -> int:
        return int(self.history.index.max())

    def is_actual(self, year: int) -> bool:
        return year in self.history.index

    def s3_cols_present(self) -> list[str]:
        e = self.emissions()
        return [c for c in S3_CATS if e[c].abs().sum() > 0]

    def totals(self, year: int) -> dict:
        e = self.emissions().loc[year]
        s3 = float(e[S3_CATS].sum())
        return {"s1": float(e["s1"]), "s2": float(e["s2"]), "s3": s3,
                "total": float(e["s1"] + e["s2"] + s3), "flag": float(e["flag"])}

    def sector_info(self) -> dict:
        info = data_lib.sectors().get(self.sector)
        if info is None:
            raise ValueError(f"unknown sector {self.sector!r}; see data/sectors.yaml")
        return info


def _frame(block: dict | None) -> pd.DataFrame:
    """Turn {year: {s1:.., s2:.., s3: {1:.., 4:..}, flag:..}} into a year-indexed frame."""
    rows = {}
    for year, rec in (block or {}).items():
        row = {}
        for k, v in (rec or {}).items():
            if k == "s3":
                for cat, val in (v or {}).items():
                    row[f"s3_{int(cat)}"] = float(val)
            else:
                row[str(k)] = float(v)
        rows[int(year)] = row
    if not rows:
        return pd.DataFrame(columns=EMISSION_COLS)
    df = pd.DataFrame.from_dict(rows, orient="index").sort_index()
    unknown = set(df.columns) - set(EMISSION_COLS)
    if unknown:
        raise ValueError(f"unknown emission keys {sorted(unknown)}")
    return df.reindex(columns=EMISSION_COLS).fillna(0.0)


def _activity(block: dict | None) -> pd.DataFrame:
    if not block:
        return pd.DataFrame()
    df = pd.DataFrame.from_dict({int(y): r for y, r in block.items()}, orient="index").sort_index()
    return df.astype(float)


def _columns(it: dict) -> list[str]:
    cols = it.get("columns")
    if cols is not None:
        return list(cols)
    scope = it.get("scope", "s3")
    cats = it.get("categories")
    if scope == "s3" and cats:
        return [f"s3_{int(c)}" for c in cats]
    if scope == "s3":
        return list(S3_CATS)
    return [scope]


def _measures(items: list | None) -> list[Measure]:
    """Read measures; a measure with ``tiers`` becomes one MAC entry per tier.

    tiers: [{share: 0.5, cost_eur_per_t: 120}, {share: 0.5, cost_eur_per_t: 230}] splits the
    abatement into blocks with rising cost (shares should sum to 1)."""
    out = []
    for it in items or []:
        side = {(f"s3_{int(k)}" if str(k).isdigit() else str(k)): float(v)
                for k, v in (it.get("side_effects") or {}).items()}
        base = dict(columns=_columns(it), start_year=int(it["start_year"]),
                    ramp_years=int(it.get("ramp_years", 1)), side_effects=side)
        tiers = it.get("tiers")
        if not tiers:
            out.append(Measure(name=it["name"], abatement_t=float(it["abatement_t"]),
                               cost_eur_per_t=float(it["cost_eur_per_t"]), **base))
            continue
        for k, t in enumerate(tiers, 1):
            out.append(Measure(name=f"{it['name']} (tier {k})",
                               abatement_t=float(it["abatement_t"]) * float(t["share"]),
                               cost_eur_per_t=float(t["cost_eur_per_t"]), **base))
    return out


def _events(items: list | None) -> list[Event]:
    out = []
    for it in items or []:
        cols = it.get("columns")
        if cols is None:
            scope = it.get("scope", "s3")
            cats = it.get("categories")
            if scope == "s3" and cats:
                cols = [f"s3_{int(c)}" for c in cats]
            elif scope == "s3":
                cols = list(S3_CATS)
            else:
                cols = [scope]
        out.append(Event(name=it["name"], year=int(it["year"]), change=float(it["change"]),
                         columns=list(cols), kind=it.get("kind", it.get("type", "step")),
                         ramp_years=int(it.get("ramp_years", 1)),
                         structural=bool(it.get("structural", False)),
                         in_forecast=bool(it.get("in_forecast", False))))
    return out


def company_from_dict(d: dict) -> Company:
    c = d["company"]
    em = d.get("emissions", {})
    comp = Company(
        name=c.get("name", "Company"),
        sector=c.get("sector", "cross_sector"),
        submission_year=int(c["submission_year"]),
        history=_frame(em.get("history")),
        forecast=_frame(em.get("forecast")),
        activity=_activity(d.get("activity")),
        events=_events(d.get("events")),
        country_income=c.get("country_income", "high"),
        region=c.get("region", "World"),
        turnover_eur=c.get("turnover_eur"),
        fte=c.get("fte"),
        balance_sheet_eur=c.get("balance_sheet_eur"),
        net_zero_year=int(c.get("net_zero_year", 2050)),
        base_year=c.get("base_year"),
        target_year=c.get("target_year"),
        first_cycle=bool(c.get("first_cycle", True)),
        submission_years=[int(y) for y in c.get("submission_years", [])],
        lce_share=c.get("lce_share"),
        electricity_growth=c.get("electricity_growth"),
        fossil_fuel_revenue_share=float(c.get("fossil_fuel_revenue_share", 0.0)),
        sda_activity=c.get("sda_activity"),
        value_added_column=c.get("value_added_column", "value_added_usd"),
        measures=_measures(d.get("measures")),
        sales_regions={str(k): float(v) for k, v in (c.get("sales_regions") or {}).items()},
        temperature_principle=c.get("temperature_principle", "grandfathering"),
        max_additional_cost_eur=(float(d["cost"]["max_additional_eur"])
                                 if d.get("cost", {}).get("max_additional_eur") is not None else None),
        discount_rate=float(d.get("cost", {}).get("discount_rate", 0.0)),
        fallback_cost_eur_per_t=(float(d["cost"]["fallback_eur_per_t"])
                                 if d.get("cost", {}).get("fallback_eur_per_t") is not None else None),
    )
    validate(comp)
    return comp


def load_company(path: str | Path) -> Company:
    with open(path, encoding="utf-8") as fh:
        return company_from_dict(yaml.safe_load(fh))


def validate(c: Company) -> None:
    if c.history.empty:
        raise ValueError("emissions.history needs at least one year")
    c.sector_info()
    if c.country_income not in ("high", "other"):
        raise ValueError("country_income must be 'high' or 'other'")
    e = c.emissions()
    if (e[["s1", "s2", *S3_CATS]] < 0).any().any():
        raise ValueError("negative emissions in input")
    if not np.isfinite(e.values).all():
        raise ValueError("non-finite emissions in input")
