import numpy as np
import pytest

from decarbtarget import load_company
from decarbtarget.costs import close_gap, max_abatement
from decarbtarget.inputs import Measure
from decarbtarget.ladder import build_ladder, recommend

CASE = "examples/industrial_manufacturer.yaml"


@pytest.fixture
def c():
    return load_company(CASE)


def test_close_gap_zero_when_met(c):
    e = c.emissions()
    f = float(e.loc[2030, ["s1", "s2"]].sum())
    g = close_gap(c, ["s1", "s2"], f * 1.1, 2030)
    assert g.gap_t < 0 and g.cost_eur == 0


def test_close_gap_merit_order(c):
    c.discount_rate = 0.0
    c.measures = [Measure("cheap", ["s1"], 2027, 10_000, 10.0), Measure("dear", ["s1"], 2027, 10_000, 100.0)]
    e = c.emissions()
    f = float(e.loc[2030, ["s1", "s2"]].sum())
    g = close_gap(c, ["s1", "s2"], f - 5_000, 2030)
    assert [n for n, _ in g.used] == ["cheap"]
    # half of the cheap measure for four years (2027-2030) at 10 EUR/t
    assert g.cost_eur == pytest.approx(0.5 * 10_000 * 10 * 4)


def test_close_gap_infeasible_without_fallback(c):
    c.fallback_cost_eur_per_t = None
    g = close_gap(c, ["s1", "s2"], 0.0, 2030)
    assert not g.feasible


def test_max_abatement_respects_budget(c):
    ab, spent = max_abatement(c, ["s1", "s2"], 2030, 1e6)
    assert spent <= 1e6 + 1e-6 and ab > 0


def test_ladder_order_and_pick(c):
    lad = build_ladder(c)
    sbti = lad[lad["family"] == "SBTi"]
    alt = lad[lad["family"] == "Alternative"]
    assert sbti.index.max() < alt.index.min()
    assert (alt["implied_temp"] > sbti["implied_temp"].max()).all()
    rec = recommend(c, lad)
    assert rec["pick"]["family"] == "SBTi" and rec["pick"]["cost_eur"] <= c.max_additional_cost_eur


def test_ladder_redirects_when_limit_tight(c):
    c.max_additional_cost_eur = 1e5
    lad = build_ladder(c)
    rec = recommend(c, lad)
    assert not rec["sbti_reachable"]
    assert rec["redirected"] and rec["pick"]["family"] == "Alternative"


def test_sda_mandatory_replaces_aca():
    c = load_company("examples/cement_producer.yaml")
    lad = build_ladder(c)
    v1 = lad[lad["rulebook"] == "v1.3.1"]
    assert len(v1) == 1 and "SDA" in v1["label"].iloc[0]
    assert np.isfinite(lad["implied_temp"]).all()


def test_side_effects_reduce_net_abatement(c):
    c.discount_rate = 0.0
    c.fallback_cost_eur_per_t = None
    cols = c.s3_cols_present()
    e = c.emissions()
    f = float(e.loc[2030, cols].sum())
    c.measures = [Measure("bev", ["s3_11"], 2027, 100_000, 10.0, side_effects={"s3_1": 0.5})]
    g = close_gap(c, cols, f - 50_000, 2030)
    assert g.feasible and g.used[0][1] == pytest.approx(1.0)      # needs full measure: 100 kt gross = 50 kt net
    assert not close_gap(c, cols, f - 60_000, 2030).feasible


def test_new_rungs_present():
    c = load_company("examples/premium_automaker.yaml")
    lad = build_ladder(c)
    assert (lad["family"] == "Own").sum() == 1
    labels = " ".join(lad["label"]) + " ".join(lad.attrs["dropped"]) + " ".join(lad.attrs["already_met"])
    assert "Climate Transition Benchmark" in labels and "National pledges" in labels
    own = lad[lad["family"] == "Own"].iloc[0]
    assert own["within_limit"]


def test_mac_table_sorted(c):
    from decarbtarget.costs import mac_table
    rows = mac_table(c, 2030)
    costs = [r["cost_eur_per_net_t"] for r in rows]
    assert costs == sorted(costs)


def test_tiers_expand_into_merit_order():
    from decarbtarget.inputs import _measures
    ms = _measures([{"name": "m", "scope": "s1", "start_year": 2027, "abatement_t": 100.0,
                     "tiers": [{"share": 0.4, "cost_eur_per_t": 10}, {"share": 0.6, "cost_eur_per_t": 30}]}])
    assert [m.abatement_t for m in ms] == [40.0, 60.0]
    assert [m.cost_eur_per_t for m in ms] == [10.0, 30.0]


def test_temperature_readings_automaker():
    c = load_company("examples/premium_automaker.yaml")
    lad = build_ladder(c)
    assert (lad["temp_basis"] == "sector").all()
    assert lad[["temp_ar6", "temp_budget"]].notna().all().all()
    s = lad[lad["family"] == "SBTi"]
    assert s["implied_temp"].is_monotonic_increasing


def test_budget_reading_without_benchmark(c):
    lad = build_ladder(c)
    assert (lad["temp_basis"] == "budget").all()


def test_already_met_alternatives_never_recommended():
    c = load_company("examples/premium_automaker.yaml")
    lad = build_ladder(c)
    e = c.emissions()
    now12 = float(e.loc[c.last_actual_year, ["s1", "s2"]].sum())
    alt = lad[lad["family"] == "Alternative"]
    assert (alt["s12_target"] < now12).all()
    assert any("AR6 C2" in x for x in lad.attrs["already_met"])


def test_budget_reading_ranks_tonnes_not_labels():
    """Same tail for all rungs: a rung with lower emissions on every scope reads cooler."""
    from decarbtarget.ladder import Rung, temperatures
    c = load_company("examples/industrial_manufacturer.yaml")
    cats = c.s3_cols_present()
    e = c.emissions()
    ty = 2030
    f12, f3 = float(e.loc[ty, ["s1", "s2"]].sum()), float(e.loc[ty, cats].sum())
    sbti = Rung("SBTi", "x", "v2.0", 2025, ty, 0.8 * f12, 0.9 * f3, cats, nzy=2040)
    own = Rung("Own", "y", "own", 2025, ty, 0.7 * f12, 0.85 * f3, cats)
    assert temperatures(c, own)["temp_budget"] < temperatures(c, sbti)["temp_budget"]


def test_common_cost_horizon_and_fallback_share():
    c = load_company("examples/premium_automaker.yaml")
    lad = build_ladder(c)
    assert lad.attrs["horizon"] == int(lad["target_year"].max())
    assert ((lad["fallback_share"] >= 0) & (lad["fallback_share"] <= 1)).all()
    assert (lad.loc[lad["fallback_eur"] > 0, "measures"].str.contains("fallback")).all()
