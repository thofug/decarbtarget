"""Interactive questionnaire that writes a case file (the YAML is the single source of truth)."""

from __future__ import annotations

from pathlib import Path

import yaml

from . import data_lib


def _ask(q: str, default=None, cast=str, optional: bool = False):
    while True:
        raw = input(f"{q}{f' [{default}]' if default is not None else ''}: ").strip()
        if not raw and default is not None:
            return default
        if not raw and optional:
            return None
        try:
            return cast(raw)
        except ValueError:
            print("  invalid value, try again")


def _emissions_year(year: int) -> dict:
    print(f"  Emissions {year} (tCO2e). Scope 3 as 'cat=value' pairs, e.g. 1=2.2e6 11=4.1e6")
    rec = {"s1": _ask("    scope 1", cast=float), "s2": _ask("    scope 2 (location-based)", cast=float)}
    raw = _ask("    scope 3", default="")
    if raw:
        rec["s3"] = {int(k): float(v) for k, v in (p.split("=") for p in raw.split())}
    flag = _ask("    FLAG emissions (0 if none)", default=0.0, cast=float)
    if flag:
        rec["flag"] = flag
    return rec


def questionnaire(path: str | Path = "case.yaml") -> None:
    print("Sectors:", ", ".join(data_lib.sectors()))
    comp = {
        "name": _ask("Company label (anonymised)", "Company"),
        "sector": _ask("Sector key", "cross_sector"),
        "country_income": _ask("Country income group (high/other)", "high"),
        "region": _ask("Region for budget allocation (see data/regions.csv)", "World"),
        "turnover_eur": _ask("Net turnover (EUR)", 0.0, float),
        "fte": _ask("Employees (FTE)", 0, int),
        "balance_sheet_eur": _ask("Balance sheet total (EUR)", 0.0, float),
        "submission_year": _ask("Planned submission year", 2027, int),
        "net_zero_year": _ask("Net-zero target year", 2050, int),
    }
    hist_years = [int(y) for y in _ask("Historical years (space separated)", "2019 2025").split()]
    history = {y: _emissions_year(y) for y in hist_years}
    fc_years = [int(y) for y in _ask("Forecast years from the planning round (space separated, empty = none)", "").split()]
    forecast = {y: _emissions_year(y) for y in fc_years}
    events = []
    while _ask("Add a regulatory or structural event? (y/n)", "n").lower().startswith("y"):
        events.append({"name": _ask("  name"), "year": _ask("  year", cast=int),
                       "change": _ask("  relative change, e.g. -0.3", cast=float),
                       "kind": _ask("  step or ramp", "step"), "ramp_years": _ask("  ramp years", 1, int),
                       "scope": _ask("  scope (s1/s2/s3)", "s3"),
                       "structural": _ask("  structural boundary change (y/n)", "n").lower().startswith("y")})
    cost = {"max_additional_eur": _ask("Maximum additional decarbonisation cost beyond the planning round, "
                                       "cumulative to the latest target year (EUR, empty = no limit)", None, float, optional=True),
            "discount_rate": _ask("Discount rate", 0.0, float),
            "fallback_eur_per_t": _ask("Cost for gaps no listed measure closes (EUR/t, empty = infeasible)", None, float, optional=True)}
    measures = []
    while _ask("Add an additional measure beyond the planning round? (y/n)", "n").lower().startswith("y"):
        measures.append({"name": _ask("  name"), "scope": _ask("  scope (s1/s2/s3)", "s1"),
                         "start_year": _ask("  start year", cast=int),
                         "ramp_years": _ask("  ramp years", 1, int),
                         "abatement_t": _ask("  abatement per year at full effect (tCO2e)", cast=float),
                         "cost_eur_per_t": _ask("  cost (EUR/tCO2e)", cast=float)})
        if measures[-1]["scope"] == "s3":
            cats = _ask("  scope 3 categories (space separated, empty = all)", "")
            if cats:
                measures[-1]["categories"] = [int(x) for x in cats.split()]
    doc = {"company": comp, "emissions": {"history": history, "forecast": forecast}, "events": events,
           "cost": {k: v for k, v in cost.items() if v is not None}, "measures": measures}
    Path(path).write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    print(f"Written {path}. Add activity data (value_added_usd, production) by hand if needed.")
