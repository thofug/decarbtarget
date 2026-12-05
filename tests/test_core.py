from pathlib import Path

import pandas as pd
import pytest

from decarbtarget import load_company
from decarbtarget.alignment import plan_series, temperature_alignment
from decarbtarget.budgets import allocate, allocate_all, global_budget, GLOBAL_GHG_2024
from decarbtarget.methods import assess, company_category_v2, s3_coverage_greedy
from decarbtarget.pathways import aca_v131, aca_v131_s12, linear_residual, sda_intensity
from decarbtarget.timing import base_year_risk, optimise

EX = Path(__file__).resolve().parents[1] / "examples"
P1 = {"nza": 0.90, "nzy": 2050, "larr_min": 0.042}
P2 = {"nza": 1.00, "nzy": 2040, "larr_min": 0.042}


@pytest.fixture(scope="module")
def ind():
    return load_company(EX / "industrial_manufacturer.yaml")


@pytest.fixture(scope="module")
def cem():
    return load_company(EX / "cement_producer.yaml")


# ---- Method Appendix V1.1, Table 1 reference rates
@pytest.mark.parametrize("by,rate", [(2024, 0.0486), (2025, 0.0513), (2026, 0.0545)])
def test_aca_s12_5050(by, rate):
    t = aca_v131_s12(50, 50, 50, 50, by, by, by + 5, P1, P2)
    assert t.larr == pytest.approx(rate, abs=5e-5)


@pytest.mark.parametrize("by,rate", [(2024, 0.0625), (2025, 0.0667), (2026, 0.0714)])
def test_aca_s2_only(by, rate):
    t = aca_v131(100, 100, by, by, by + 5, **P2)
    assert t.larr == pytest.approx(rate, abs=5e-5)


def test_aca_s1_floor_and_scope3():
    t = aca_v131(100, 100, 2025, 2025, 2030, **P1)
    assert t.floor_applied and t.reduction == pytest.approx(0.21)
    t3 = aca_v131(100, 100, 2025, 2025, 2030, 0.75, 2050, 0.025)
    assert t3.reduction == pytest.approx(0.15)
    assert t3.larr == pytest.approx(0.03)


def test_aca_progress_to_date_and_ambition_floor():
    # strong past reduction: MRY-anchored target, converted to base year
    t = aca_v131(100, 60, 2019, 2025, 2030, **P1)
    assert t.e_target == pytest.approx(60 * (1 - 0.036 * 5))
    # reduction to date close to 90 %: ambition floor (Eq. 9-10)
    t = aca_v131(100, 12, 2015, 2025, 2030, **P1)
    assert t.ambition_floor and t.reduction <= 0.90 + 1e-9


def test_linear_residual():
    t = linear_residual(100, 2025, 2030, 0.9, 2050)
    assert t.reduction == pytest.approx(0.18)


def test_sda_converges():
    path = pd.Series({2020: 0.6, 2050: 0.1})
    assert sda_intensity(0.8, 2020, 2050, path) == pytest.approx(0.1)
    assert sda_intensity(0.8, 2020, 2020, path) == pytest.approx(0.8)


# ---- Module 1
def test_assess_both_rulebooks(ind):
    a1 = assess(ind, "v1.3.1")
    assert all(ok for _, ok, _ in a1.checks)
    assert {"S1+2", "S3", "Long-term"} <= set(a1.table()["block"])
    a2 = assess(ind, "v2.0")
    assert a2.category == "A" and a2.base_year == a2.most_recent_year


def test_category_b(ind):
    import copy
    small = copy.copy(ind)
    small.turnover_eur, small.fte, small.balance_sheet_eur = 1e7, 50, 1e6
    small.history = ind.history * 0.01
    assert company_category_v2(small)[0] == "B"


def test_sda_mandatory(cem):
    t = assess(cem, "v1.3.1").table()
    assert (t[t["method"].str.startswith("SDA")]["status"] == "required").all()


def test_s3_coverage():
    assert s3_coverage_greedy({"a": 0.5, "b": 0.3, "c": 0.2}, 0.67) == ["a", "b"]


# ---- Module 2
def test_optimise(ind):
    res = optimise(ind)
    assert not res["all"].empty
    assert res["S3"]["pareto"]["pareto"].all()
    v1 = res["all"][(res["all"]["rulebook"] == "v1.3.1") & (res["all"]["group"] == "S3")]
    assert (v1["coverage"].str.len() > 0).all()


def test_base_year_risk():
    s = pd.Series({2016: 100, 2017: 100, 2018: 125, 2019: 100, 2020: 100})
    dev, flags = base_year_risk(s, 2018)
    assert dev == pytest.approx(0.25) and flags


# ---- Module 3
def test_global_budget_sources():
    assert global_budget(1.5, 0.5, "igcc_2025") == pytest.approx(130)
    assert global_budget(1.5, 0.5, "ipcc_ar6") == pytest.approx(250)
    assert global_budget(2.0, 0.5, "ipcc_ar6") > global_budget(1.7, 0.5, "ipcc_ar6")


def test_grandfathering_share(ind):
    r = allocate(ind, "grandfathering", 1.5)
    e = ind.totals(ind.last_actual_year)
    assert r.share == pytest.approx((e["s1"] + e["s2"]) / GLOBAL_GHG_2024)
    assert r.pathway.sum() == pytest.approx(r.budget_t, rel=1e-6)


def test_allocate_all_runs(ind):
    df = allocate_all(ind)
    assert len(df) == 8
    assert "error" not in df.columns


# ---- Module 4
def test_cdp_regression_example():
    # Methodology V1: 30 % over 2015-2030 -> LAR 2 % -> 2.08 deg C (mid-term model)
    assert 2.70 - 0.31 * 2.0 == pytest.approx(2.08)


def test_alignment(ind):
    df = temperature_alignment(ind)
    assert df["temperature"].notna().sum() >= 6
    assert df["temperature"].between(1.2, 6.0).all()
    assert plan_series(ind).index.max() == 2100
