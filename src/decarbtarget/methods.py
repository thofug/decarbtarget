"""Module 1: which SBTi target-setting methods apply, and what they demand.

``assess(company, rulebook)`` returns an Assessment: company category (V2), required target
blocks, every eligible method with its computed minimum target, warnings and rule checks.
Rulebooks are switchable: "v1.3.1" (CNZS V1.3.1 + Near-Term Criteria V5.3.1) and "v2.0".
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from . import data_lib
from .inputs import Company, S3_CATS
from .pathways import (aca_v131, aca_v131_s12, intensity_yoy, lce_alignment,
                       linear_residual, re_milestone, sda_intensity)


@dataclass
class TargetOption:
    block: str                 # "S1+2", "S1", "S2", "S3", "FLAG", "Long-term"
    method: str
    status: str                # "required", "eligible", "optional", "info"
    base_year: int | None = None
    target_year: int | None = None
    base_value: float | None = None
    target_value: float | None = None
    reduction: float | None = None
    larr: float | None = None
    unit: str = "tCO2e"
    coverage: list[str] = field(default_factory=list)
    criterion: str = ""
    note: str = ""


@dataclass
class Assessment:
    rulebook: str
    category: str | None
    base_year: int
    most_recent_year: int
    target_year: int
    options: list[TargetOption] = field(default_factory=list)
    checks: list[tuple[str, bool, str]] = field(default_factory=list)   # (rule, ok, detail)
    warnings: list[str] = field(default_factory=list)

    def table(self) -> pd.DataFrame:
        return pd.DataFrame([o.__dict__ for o in self.options])


# ---------------------------------------------------------------- helpers
def company_category_v2(c: Company) -> tuple[str, str]:
    """CNZS V2.0 Table 1."""
    r = data_lib.rulebook("v2.0")["company_category"]
    a = r["any_country_A"]
    if (c.turnover_eur or 0) >= a["turnover_eur"] or (c.fte or 0) >= a["fte"]:
        return "A", "turnover >= EUR 450 m or FTE >= 1,000"
    if c.country_income == "high":
        h = r["high_income_A"]
        s12 = c.totals(c.last_actual_year)
        if s12["s1"] + s12["s2"] >= h["s12_tco2e"]:
            return "A", "high-income country, scope 1+2 >= 10,000 tCO2e"
        n = sum([(c.balance_sheet_eur or 0) >= h["balance_sheet_eur"],
                 (c.turnover_eur or 0) >= h["turnover_eur"], (c.fte or 0) >= h["fte"]])
        if n >= 2:
            return "A", "high-income country, two of balance sheet / turnover / FTE thresholds"
    return "B", "below Category A thresholds"


def s3_coverage_greedy(shares: dict[str, float], minimum: float) -> list[str]:
    """Largest categories first until the coverage threshold is met."""
    out, acc = [], 0.0
    for col, sh in sorted(shares.items(), key=lambda kv: -kv[1]):
        if acc >= minimum - 1e-12:
            break
        out.append(col)
        acc += sh
    return out


def s3_significant(shares: dict[str, float], threshold: float) -> list[str]:
    """V2 C14.1: every category 1-14 with >= threshold of scope 3 (cat 15 excluded)."""
    return [c for c, sh in shares.items() if sh >= threshold and c != "s3_15"]


def _s3_shares(c: Company, year: int) -> dict[str, float]:
    row = c.emissions().loc[year, S3_CATS]
    tot = float(row.sum())
    return {col: float(v) / tot for col, v in row.items() if v > 0} if tot > 0 else {}


def default_years(c: Company, rid: str) -> tuple[int, int, int]:
    """(base year, most recent year, target year) when the user does not fix them."""
    mry = c.last_actual_year
    if rid == "v2.0":
        by = mry
        ty = c.target_year or by + data_lib.rulebook(rid)["target_year"]["cycle_years"]
        return by, mry, ty
    rb = data_lib.rulebook(rid)
    by = int(c.base_year) if c.base_year else mry
    ty = c.target_year or max(2030, c.submission_year + rb["target_year"]["min_years_from_submission"])
    return by, mry, int(ty)


def finz_placeholder(c: Company) -> Assessment:
    """FINZ is held open: report the route and stop."""
    a = Assessment("FINZ", None, c.last_actual_year, c.last_actual_year, c.last_actual_year)
    a.warnings.append("Financial institution: the Financial Institutions Net-Zero Standard (FINZ) "
                      "applies. Not implemented yet; interface held open in methods.finz_placeholder.")
    return a


# ---------------------------------------------------------------- main
def assess(c: Company, rid: str = "v1.3.1", by: int | None = None, mry: int | None = None,
           ty: int | None = None, s3_cover: list[str] | None = None) -> Assessment:
    info = c.sector_info()
    if info.get("route") == "finz":
        return finz_placeholder(c)
    d_by, d_mry, d_ty = default_years(c, rid)
    by, mry, ty = by or d_by, mry or d_mry, ty or d_ty
    if rid == "v2.0":
        by = mry
    if rid == "v1.3.1":
        a = _assess_v131(c, by, mry, ty, s3_cover)
    elif rid == "v2.0":
        a = _assess_v20(c, mry, ty)
    else:
        raise ValueError(rid)
    _common_flags(c, a, info, rid)
    return a


def _common_flags(c: Company, a: Assessment, info: dict, rid: str) -> None:
    if info.get("route") == "oil_gas" or c.fossil_fuel_revenue_share >= 0.5:
        a.warnings.append("Oil and gas / fossil fuel revenue: check the current SBTi oil and gas "
                          "status before investing in a submission; cat. 11 must be covered.")
    if info.get("sda_mandatory"):
        a.warnings.append(f"{info['label']}: sector guidance is mandatory for the core boundary.")
    if info.get("notes"):
        a.warnings.append(f"Sector note: {info['notes'].strip()}")
    if rid == "v1.3.1":
        a.warnings.append("V1.3.1 accepts submissions until 31 Jan 2028; V2.0 is mandatory from 1 Feb 2028.")


def _flag_block(c: Company, a: Assessment, by: int, mry: int, ty: int, params: dict,
                info: dict, criterion: str, v2: bool) -> None:
    t_mry = c.totals(mry)
    share = t_mry["flag"] / t_mry["total"] if t_mry["total"] else 0.0
    trigger = data_lib.rulebook("v1.3.1")["flag"]["trigger_share_of_total"]
    required = share >= trigger or info.get("flag_designated", False)
    if not required and share == 0:
        return
    e = c.emissions()
    if v2:
        t = linear_residual(e.loc[by, "flag"], by, ty, params["nza"], params["nzy"], c.net_zero_year)
    else:
        t = aca_v131(e.loc[by, "flag"], e.loc[mry, "flag"], by, mry, ty, params["nza"],
                     params["nzy"], params["larr_min"], c.net_zero_year)
    a.options.append(TargetOption(
        "FLAG", "FLAG absolute (land-based, removals allowed)",
        "required" if required else "optional", by, ty, t.e_base, t.e_target, t.reduction, t.larr,
        criterion=criterion,
        note=f"FLAG share {share:.0%} (trigger {trigger:.0%}); plus no-deforestation commitment"))


# ---------------------------------------------------------------- V1.3.1
def _assess_v131(c: Company, by: int, mry: int, ty: int, s3_cover: list[str] | None) -> Assessment:
    rb = data_lib.rulebook("v1.3.1")
    info = c.sector_info()
    aca = rb["aca"]
    e = c.emissions()
    a = Assessment("v1.3.1", None, by, mry, ty)
    sub = c.submission_year

    # rule checks
    a.checks += [
        ("Base year no earlier than 2015 (C16)", by >= rb["base_year"]["earliest"], str(by)),
        (f"Most recent year within {rb['most_recent_year']['max_lag_years']} years of submission",
         sub - mry <= rb["most_recent_year"]["max_lag_years"], f"MRY {mry}, submission {sub}"),
        ("Target year 5-10 years from submission (C17)",
         rb["target_year"]["min_years_from_submission"] <= ty - sub <= rb["target_year"]["max_years_from_submission"],
         f"TY {ty}, submission {sub}"),
        ("Base year is actual data", c.is_actual(by), "forecast years cannot be base years"),
    ]

    # Scope 1+2
    s1_by, s2_by = e.loc[by, "s1"], e.loc[by, "s2"]
    s1_m, s2_m = e.loc[mry, "s1"], e.loc[mry, "s2"]
    sda_key = info.get("sda")
    sda_mand = bool(info.get("sda_mandatory"))
    aca_status = "eligible" if not sda_mand else "info"
    t12 = aca_v131_s12(s1_by, s2_by, s1_m, s2_m, by, mry, ty, aca["scope1"], aca["scope2"],
                       c.net_zero_year)
    a.options.append(TargetOption("S1+2", "ACA 1.5 °C, combined scope 1+2", aca_status, by, ty,
                                  t12.e_base, t12.e_target, t12.reduction, t12.larr,
                                  criterion="C16.1 / Method Appendix Eq. 1-10",
                                  note=t12.note + ("; 4.2 % floor binds" if t12.floor_applied else "")))
    for blk, col, p in (("S1", "s1", aca["scope1"]), ("S2", "s2", aca["scope2"])):
        t = aca_v131(e.loc[by, col], e.loc[mry, col], by, mry, ty, p["nza"], p["nzy"],
                     p["larr_min"], c.net_zero_year)
        a.options.append(TargetOption(blk, f"ACA 1.5 °C, separate {blk}", aca_status, by, ty,
                                      t.e_base, t.e_target, t.reduction, t.larr,
                                      criterion="Method Appendix Table 2",
                                      note="floor binds" if t.floor_applied else ""))
    _sda_option(c, a, by, ty, sda_key, sda_mand)
    re_ty = re_milestone(rb["renewable_electricity"]["milestones"], ty)
    a.options.append(TargetOption("S2", "Renewable electricity sourcing (alternative for S2)",
                                  "eligible", by, ty, c.lce_share, re_ty, None, None, unit="share",
                                  criterion="RE target: 80 % by 2025, 100 % by 2030",
                                  note="counts for scope 2 only"))

    # Scope 3
    tot = c.totals(mry)
    s3_share = tot["s3"] / tot["total"] if tot["total"] else 0.0
    trig = rb["scope3"]["trigger_share_of_total"]
    s3_req = s3_share >= trig
    shares = _s3_shares(c, mry)
    cover = s3_cover or s3_coverage_greedy(shares, rb["scope3"]["near_term_coverage"])
    cov = sum(shares.get(col, 0.0) for col in cover)
    a.checks.append((f"Scope 3 target required if S3 >= {trig:.0%} of total (C4)", True,
                     f"S3 share {s3_share:.0%} -> {'required' if s3_req else 'not required'}"))
    if shares:
        a.checks.append((f"Scope 3 near-term coverage >= {rb['scope3']['near_term_coverage']:.0%} (C6)",
                         cov >= rb["scope3"]["near_term_coverage"] - 1e-9, f"{cov:.0%} via {cover}"))
        st = "required" if s3_req else "optional"
        e3_by = float(e.loc[by, cover].sum())
        e3_m = float(e.loc[mry, cover].sum())
        for key, label, status in (("scope3_wb2c", "ACA well-below 2 °C (minimum)", st),
                                   ("scope3_15c", "ACA 1.5 °C", "optional")):
            p = aca[key]
            t = aca_v131(e3_by, e3_m, by, mry, ty, p["nza"], p["nzy"], p["larr_min"], c.net_zero_year)
            a.options.append(TargetOption("S3", label, status, by, ty, t.e_base, t.e_target,
                                          t.reduction, t.larr, coverage=cover,
                                          criterion="C18.1 / Method Appendix"))
        _intensity_options(c, a, by, ty, cover, rb["scope3"]["intensity_yoy_rate"], st)
        a.options.append(TargetOption("S3", "Supplier / customer engagement (share of emissions "
                                      "from suppliers with SBTs within 5 years)", "eligible", by,
                                      min(ty, sub + 5), coverage=cover, unit="share",
                                      criterion="Near-term criteria, scope 3 engagement",
                                      note="combine with emission targets to reach coverage"))
    _flag_block(c, a, by, mry, ty, aca["flag"], info, "FLAG guidance / Method Appendix", False)

    lt = rb["long_term"]
    nzy = min(c.net_zero_year, lt["latest_year"])
    base_tot = c.totals(by)["total"]
    a.options.append(TargetOption("Long-term", "Absolute reduction of all scopes", "optional", by, nzy,
                                  base_tot, base_tot * (1 - lt["min_reduction"]), lt["min_reduction"],
                                  lt["min_reduction"] / (nzy - by),
                                  criterion="Net-Zero Standard: >= 90 %, coverage 95 % S1+2 / 90 % S3",
                                  note="required for a net-zero claim"))
    return a


def _sda_option(c: Company, a: Assessment, by: int, ty: int, key: str | None, mandatory: bool) -> None:
    if not key:
        return
    path = data_lib.sda_pathway(key)
    act = c.sda_activity
    if path is None or not act or act not in c.activity.columns or by not in c.activity.index:
        a.options.append(TargetOption("S1+2", f"SDA intensity ({key})",
                                      "required" if mandatory else "eligible", by, ty,
                                      note="needs sector pathway and company activity data "
                                           "(company.sda_activity)"))
        return
    e = c.emissions()
    i_by = (e.loc[by, "s1"] + e.loc[by, "s2"]) / c.activity.loc[by, act]
    i_ty = sda_intensity(i_by, by, ty, path)
    a.options.append(TargetOption("S1+2", f"SDA intensity ({key})", "required" if mandatory else "eligible",
                                  by, ty, i_by, i_ty, 1 - i_ty / i_by, None,
                                  unit=f"{path.attrs['unit']} (company activity '{act}')",
                                  criterion="Sector guidance, SDA",
                                  note="pathway values indicative (ASSUMPTION), replace with SBTi tool"))


def _intensity_options(c: Company, a: Assessment, by: int, ty: int, cover: list[str],
                       rate: float, status: str) -> None:
    if c.activity.empty or by not in c.activity.index:
        return
    e3_by = float(c.emissions().loc[by, cover].sum())
    for col, kind in ((c.value_added_column, "economic"), (c.sda_activity, "physical")):
        if col and col in c.activity.columns and c.activity.loc[by, col] > 0:
            i_by = e3_by / c.activity.loc[by, col]
            i_ty, red = intensity_yoy(i_by, by, ty, rate)
            a.options.append(TargetOption("S3", f"{kind.capitalize()} intensity, {rate:.0%} per year",
                                          "eligible", by, ty, i_by, i_ty, red, None,
                                          unit=f"tCO2e per {col}", coverage=cover,
                                          criterion="Scope 3 intensity (7 % YoY)",
                                          note="absolute emissions may rise with growth"))


# ---------------------------------------------------------------- V2.0
def _assess_v20(c: Company, mry: int, ty: int) -> Assessment:
    rb = data_lib.rulebook("v2.0")
    lr = rb["linear_residual"]
    info = c.sector_info()
    cat, why = company_category_v2(c)
    by = mry
    e = c.emissions()
    a = Assessment("v2.0", cat, by, mry, ty)
    a.warnings.append(f"Company category {cat}: {why}.")
    cyc = rb["target_year"]["cycle_years"]
    a.checks += [
        ("Base year = most recent year with comprehensive data (C4.1)", c.is_actual(by), str(by)),
        ("Near-term cycle of five years (C9.2)", ty - by == cyc or (c.first_cycle and ty - by < cyc),
         f"{by}-{ty}" + (" (shorter first cycle, C9.2a)" if ty - by < cyc else "")),
        ("Submission from 1 Feb 2027", c.submission_year >= 2027, str(c.submission_year)),
    ]
    sda_key, sda_mand = info.get("sda"), bool(info.get("sda_mandatory"))
    # Scope 1
    t1 = linear_residual(e.loc[by, "s1"], by, ty, lr["scope1"]["nza"], lr["scope1"]["nzy"], c.net_zero_year)
    a.options.append(TargetOption("S1", "Absolute, linear to residual (C10.2a)",
                                  "info" if sda_mand else "eligible", by, ty, t1.e_base, t1.e_target,
                                  t1.reduction, t1.larr, criterion="C10.1-C10.2",
                                  note="100 % coverage; residual level per pathway (ASSUMPTION 90 % by 2050)"))
    _sda_option(c, a, by, ty, sda_key, sda_mand)
    if sda_key:
        a.warnings.append("Scope 1 intensity or asset transition targets trigger a long-term scope 1 "
                          "target (C11).")
    # Scope 2
    t2 = linear_residual(e.loc[by, "s2"], by, ty, lr["scope2"]["nza"], lr["scope2"]["nzy"], c.net_zero_year)
    growth = c.electricity_growth or 0.0
    s2_emis_req = cat == "A" and growth > rb["scope2"]["high_growth_trigger"]
    a.options.append(TargetOption("S2", "Absolute, linear to residual (C12.2b)",
                                  "required" if s2_emis_req else "eligible", by, ty, t2.e_base, t2.e_target,
                                  t2.reduction, t2.larr, criterion="C12.2b / C12.4",
                                  note="location-based inventory (C9.4)"
                                       + ("; electricity growth > 20 % p.a. makes this mandatory" if s2_emis_req else "")))
    if c.lce_share is not None:
        lce_ty = lce_alignment(c.lce_share, by, ty, rb["lce"]["full_year"])
        a.options.append(TargetOption("S2", "Low-carbon electricity alignment (C12.2a)", "eligible", by, ty,
                                      c.lce_share, lce_ty, None, None, unit="LCE share",
                                      criterion="C12.2a", note="linear to 100 % LCE (ASSUMPTION year 2040)"))
    # Scope 3
    shares = _s3_shares(c, mry)
    if shares:
        boundary = s3_significant(shares, rb["coverage"]["scope3_significant_category"])
        st = "required" if cat == "A" else "optional"
        e3 = float(e.loc[by, boundary].sum())
        t3 = linear_residual(e3, by, ty, lr["scope3"]["nza"], lr["scope3"]["nzy"], c.net_zero_year)
        cov = sum(shares[x] for x in boundary)
        a.checks.append(("Scope 3 boundary = all categories >= 5 % (C14.1)", True,
                         f"{len(boundary)} categories, {cov:.0%} of S3"))
        a.options.append(TargetOption("S3", "Option 1: overarching absolute, linear to residual (C15.1)",
                                      st, by, ty, t3.e_base, t3.e_target, t3.reduction, t3.larr,
                                      coverage=boundary, criterion="C15.1"))
        a.options.append(TargetOption("S3", "Option 2: supplier / customer alignment (C15.2)", "eligible",
                                      by, ty, coverage=boundary, unit="share aligned",
                                      criterion="C15.2", note="share of tier 1 suppliers/customers (emissions, "
                                      "spend or revenue) in transition or net-zero aligned"))
        a.options.append(TargetOption("S3", "Option 3: category / activity targets (C15.3)", "eligible",
                                      by, ty, coverage=boundary, criterion="C15.3, Table 3",
                                      note="sector pathways for commodities (group A), linear residual "
                                           "otherwise; EIAs >= 5 % of S3 (C6.3)"))
    _flag_block(c, a, by, mry, ty, lr["flag"], info, "V2 FLAG requirements (VERIFY)", True)
    a.options.append(TargetOption("Long-term", "Residual levels by 2050 at the latest (C9.3, C13, C16)",
                                  "optional", by, min(c.net_zero_year, 2050),
                                  note="mandatory for S1 if S1 uses intensity or asset transition (C11); "
                                       "net-zero target optional (C17)"))
    a.warnings.append("Ongoing emissions responsibility (C40): choose Engaged / Advanced / Leadership level; "
                      "from 2035 removals >= 1 % of ongoing emissions (C45).")
    return a
