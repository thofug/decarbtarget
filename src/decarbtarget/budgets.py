"""Module 3: carbon budgets and effort-sharing allocation (independent of SBTi).

Chain: global remaining budget (IPCC AR6 or IGCC 2025) -> optional region (equity principle)
-> company (activity or value-added share) -> budget-consistent company pathway.

Principles (see docs/method.md for references and the reasoning behind each):
  grandfathering               company share of current global emissions
  value_added_share            company share of world GDP (economic, "per dollar")
  geva                         GHG per value added falls at the global rate (Randers 2012)
  equal_per_capita             region share of population, then company VA share in region
  equal_cumulative_per_capita  equal per capita incl. emissions since 1990 (responsibility)
  contraction_convergence      region share moves from grandfathering to per capita by a year
  ability_to_pay               per capita share scaled by (GDP per capita)^-1/3
  greenhouse_development_rights  BAU minus mitigation burden by responsibility-capacity index
All CO2 budgets; for GHG targets the budget is scaled by global GHG / CO2 (ASSUMPTION).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import data_lib
from .inputs import Company, S3_CATS

# Global reference values (ASSUMPTION where noted)
GLOBAL_GHG_2024 = 56.8e9        # tCO2e, Forster et al. 2026 Sect. 2.2
GLOBAL_CO2_2024 = 43.2e9        # tCO2 (38.6 fossil + 4.6 LULUCF), same source
GLOBAL_CO2_RATE = 42.0e9        # tCO2/yr at 2025 level incl. cement carbonation, same source Sect. 9
EMITTED_2020_2025 = 250.0       # GtCO2 emitted 2020-2025, same source Sect. 9
GDP_GROWTH = 0.03               # ASSUMPTION: global real GDP growth p.a. for GEVA
GDR_THRESHOLD = 7500.0          # int$ per capita development threshold (Baer et al. 2008)
GDR_WEIGHT_R = 0.4              # weight of responsibility in the RCI (Baer et al. 2008)

PRINCIPLES = ["grandfathering", "value_added_share", "geva", "equal_per_capita",
              "equal_cumulative_per_capita", "contraction_convergence", "ability_to_pay",
              "greenhouse_development_rights"]
SOURCES = {"ipcc_ar6": "ipcc_ar6_rcb.csv", "igcc_2025": "igcc2025_rcb.csv"}


# ---------------------------------------------------------------- global budget
def global_budget(temperature: float, likelihood: float = 0.5, source: str = "ipcc_ar6",
                  start_year: int = 2026) -> float:
    """Remaining global CO2 budget in GtCO2 from the start of ``start_year``.

    AR6 values start in 2020; they are moved to ``start_year`` by subtracting actual 2020-2025
    emissions and 42 GtCO2/yr after that (ASSUMPTION). IGCC values start in 2026.
    Outside 1.5-2.0 deg C the table is extrapolated linearly (TCRE is close to linear).
    """
    tab = data_lib.table(SOURCES[source])
    col = f"p{int(round(likelihood * 100))}"
    if col not in tab.columns:
        raise ValueError(f"likelihood {likelihood} not in {source}; columns {list(tab.columns)}")
    t, b = tab["temperature"].to_numpy(float), tab[col].to_numpy(float)
    if temperature <= t[0]:
        val = b[0] + (temperature - t[0]) * (b[1] - b[0]) / (t[1] - t[0])
    elif temperature >= t[-1]:
        val = b[-1] + (temperature - t[-1]) * (b[-1] - b[-2]) / (t[-1] - t[-2])
    else:
        val = float(np.interp(temperature, t, b))
    if source == "ipcc_ar6":
        val -= EMITTED_2020_2025 + GLOBAL_CO2_RATE / 1e9 * max(0, start_year - 2026)
    else:
        val -= GLOBAL_CO2_RATE / 1e9 * max(0, start_year - 2026)
    return float(val)


def global_pathway(budget_gt: float, start_year: int = 2026, e0: float = GLOBAL_CO2_RATE) -> pd.Series:
    """Linear decline from e0 to zero that uses exactly the budget (tCO2 per year)."""
    b = max(budget_gt, 0.0) * 1e9
    n = 2 * b / e0 if e0 > 0 else 0.0
    years = np.arange(start_year, start_year + int(np.ceil(n)) + 2)
    vals = np.clip(e0 * (1 - (years - start_year + 0.5) / n), 0, None) if n > 0 else np.zeros(len(years))
    s = pd.Series(vals, index=years)
    if s.sum() > 0:
        s *= b / s.sum()
    return s


# ---------------------------------------------------------------- company data
@dataclass
class BudgetResult:
    principle: str
    share: float                 # company share of the global (gas-basis) budget
    budget_t: float              # company budget from start year (tCO2e)
    pathway: pd.Series           # budget-consistent company pathway (tCO2e/yr)
    e_ref: float
    notes: list[str] = field(default_factory=list)

    def reduction(self, year: int) -> float:
        v = float(self.pathway.get(year, 0.0))
        return 1 - v / self.e_ref if self.e_ref else float("nan")


def company_emissions(c: Company, scopes: str = "s12", year: int | None = None) -> float:
    e = c.emissions()
    y = year or c.last_actual_year
    s12 = float(e.loc[y, "s1"] + e.loc[y, "s2"])
    if scopes == "s12":
        return s12
    if scopes == "s123":
        return s12 + float(e.loc[y, S3_CATS].sum())
    raise ValueError("scopes must be 's12' or 's123'")


def _region(name: str) -> pd.Series:
    tab = data_lib.table("regions.csv").set_index("region")
    if name not in tab.index:
        raise ValueError(f"region {name!r} not in data/regions.csv")
    return tab.loc[name]


def _va(c: Company, year: int) -> float:
    col = c.value_added_column
    if c.activity.empty or col not in c.activity.columns:
        raise ValueError(f"principle needs company value added (activity column '{col}', USD)")
    a = c.activity[col].dropna()
    y = year if year in a.index else int(a.index[a.index <= year].max())
    return float(a.loc[y])


def _company_pathway(e0: float, budget_t: float, start_year: int) -> pd.Series:
    """Linear company decline from e0 to zero that uses the company budget."""
    if budget_t <= 0 or e0 <= 0:
        return pd.Series([0.0], index=[start_year])
    n = 2 * budget_t / e0
    years = np.arange(start_year, start_year + int(np.ceil(n)) + 2)
    vals = np.clip(e0 * (1 - (years - start_year + 0.5) / n), 0, None)
    s = pd.Series(vals, index=years)
    return s * (budget_t / s.sum()) if s.sum() > 0 else s


# ---------------------------------------------------------------- allocation
def allocate(c: Company, principle: str, temperature: float = 1.5, likelihood: float = 0.5,
             source: str = "ipcc_ar6", scopes: str = "s12", gas: str = "ghg_scaled",
             start_year: int = 2026, convergence_year: int = 2050) -> BudgetResult:
    """Company carbon budget (tCO2e from ``start_year``) under one allocation principle."""
    notes = []
    b_gt = global_budget(temperature, likelihood, source, start_year)
    scale = GLOBAL_GHG_2024 / GLOBAL_CO2_2024 if gas == "ghg_scaled" else 1.0
    if gas == "ghg_scaled":
        notes.append(f"CO2 budget scaled by global GHG/CO2 = {scale:.2f} (ASSUMPTION)")
    b_world = b_gt * 1e9 * scale
    ref_year = c.last_actual_year
    e_ref = company_emissions(c, scopes, ref_year)
    e_world = GLOBAL_GHG_2024 if gas == "ghg_scaled" else GLOBAL_CO2_2024
    if scopes == "s123":
        notes.append("scope 1+2+3 against the global total double counts value chains; "
                     "read as 'if every chain behaved like this one'")
    w = _region("World")
    path_w = global_pathway(b_gt, start_year) * scale

    if principle == "grandfathering":
        share = e_ref / e_world
        budget = share * b_world
    elif principle == "value_added_share":
        share = _va(c, ref_year) / (w["gdp_ppp_tn_intd"] * 1e12)
        budget = share * b_world
        notes.append("company value added (USD) vs world GDP (PPP int$) (ASSUMPTION)")
    elif principle == "geva":
        va = c.activity[c.value_added_column].dropna() if c.value_added_column in c.activity else None
        if va is None or va.empty:
            raise ValueError("GEVA needs value added in activity data")
        g_c = _growth(va)
        if b_gt <= 0 or path_w.iloc[0] <= 0:
            budget = e_ref / e_world * b_world      # no global budget left: overspend share
            share = budget / b_world if b_world else float("nan")
            return BudgetResult(principle, share, float(budget),
                                _company_pathway(e_ref, budget, start_year), e_ref, notes)
        yrs = path_w.index.to_numpy()
        rel = (1 + g_c) ** (yrs - start_year) / (1 + GDP_GROWTH) ** (yrs - start_year)
        comp = e_ref * (path_w.to_numpy() / path_w.iloc[0]) * rel
        budget = float(comp.sum())
        share = budget / b_world if b_world else float("nan")
        notes.append(f"company VA growth {g_c:.1%} p.a. vs world GDP {GDP_GROWTH:.0%} p.a. (ASSUMPTION)")
    else:
        if scopes == "s123":
            notes.append("region and value-added principles allocate production-based budgets; "
                         "against scope 1+2+3 they understate the budget (use s12)")
        r = _region(c.region)
        va_share = _va(c, ref_year) / (r["gdp_ppp_tn_intd"] * 1e12)
        pop_share = r["population_bn"] / w["population_bn"]
        if principle == "equal_per_capita":
            region_budget = pop_share * b_world
        elif principle == "equal_cumulative_per_capita":
            cum_w = (w["cum_co2_1990_2024_gt"] + w["co2_fossil_gt"]) * 1e9 * scale
            cum_r = (r["cum_co2_1990_2024_gt"] + r["co2_fossil_gt"]) * 1e9 * scale
            region_budget = pop_share * (b_world + cum_w) - cum_r
            notes.append("historical responsibility from 1990, fossil CO2 only (ASSUMPTION)")
        elif principle == "contraction_convergence":
            gf = r["co2_fossil_gt"] / w["co2_fossil_gt"]
            yrs = path_w.index.to_numpy()
            frac = np.clip((yrs - start_year) / max(1, convergence_year - start_year), 0, 1)
            region_budget = float(((gf + (pop_share - gf) * frac) * path_w.to_numpy()).sum())
            notes.append(f"convergence to equal per capita by {convergence_year}")
        elif principle == "ability_to_pay":
            gdppc_r = r["gdp_ppp_tn_intd"] / r["population_bn"]
            gdppc_w = w["gdp_ppp_tn_intd"] / w["population_bn"]
            region_budget = pop_share * (gdppc_r / gdppc_w) ** (-1 / 3) * b_world
            notes.append("per capita share x (GDPpc / world GDPpc)^-1/3, not renormalised (stylised)")
        elif principle == "greenhouse_development_rights":
            horizon = len(path_w)
            bau_w = w["co2_fossil_gt"] * 1e9 * scale * horizon
            bau_r = r["co2_fossil_gt"] * 1e9 * scale * horizon
            cap = lambda x: max(0.0, x["gdp_ppp_tn_intd"] * 1e12 - GDR_THRESHOLD * x["population_bn"] * 1e9)
            rci = GDR_WEIGHT_R * r["cum_co2_1990_2024_gt"] / w["cum_co2_1990_2024_gt"] \
                + (1 - GDR_WEIGHT_R) * cap(r) / cap(w)
            region_budget = bau_r - rci * (bau_w - b_world)
            notes.append(f"RCI {rci:.3f}; BAU = constant current emissions over {horizon} years; "
                         "aggregate capacity, no intra-country income distribution (ASSUMPTION)")
        else:
            raise ValueError(f"unknown principle {principle!r}; choose from {PRINCIPLES}")
        budget = region_budget * va_share
        share = budget / b_world if b_world else float("nan")
        notes.append(f"region {c.region}: company VA share {va_share:.2e} of regional GDP")
        if region_budget < 0:
            notes.append("region budget negative: already overspent under this principle")
    return BudgetResult(principle, share, float(budget), _company_pathway(e_ref, budget, start_year),
                        e_ref, notes)


def _growth(series: pd.Series) -> float:
    s = series.dropna()
    if len(s) < 2:
        return GDP_GROWTH
    y0, y1 = int(s.index.min()), int(s.index.max())
    return float((s.loc[y1] / s.loc[y0]) ** (1 / (y1 - y0)) - 1) if s.loc[y0] > 0 else GDP_GROWTH


def allocate_all(c: Company, principles: list[str] | None = None, **kw) -> pd.DataFrame:
    rows = []
    for p in principles or PRINCIPLES:
        try:
            r = allocate(c, p, **kw)
        except ValueError as exc:
            rows.append({"principle": p, "error": str(exc)})
            continue
        rows.append({"principle": p, "share": r.share, "budget_t": r.budget_t,
                     "years_at_current": r.budget_t / r.e_ref if r.e_ref else np.nan,
                     "red_2030": r.reduction(2030), "red_2035": r.reduction(2035),
                     "zero_year": int(r.pathway[r.pathway > 0].index.max()) if (r.pathway > 0).any() else None,
                     "notes": "; ".join(r.notes)})
    return pd.DataFrame(rows)
