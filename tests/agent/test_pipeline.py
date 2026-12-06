import json
import types

import pytest
import synth

from decarbtarget.agent import (
    acquisition,
    adapter,
    approval,
    decision,
    evidence,
    memo,
    pdf,
    reconciliation,
    validation,
)
from decarbtarget.agent.llm import ChatResult, ParseResult
from decarbtarget.agent.units import to_eur
from decarbtarget.eval import cli as eval_cli
from decarbtarget.eval import metrics


def _rec(years=None, llm=None, *, tmp_path):
    path = tmp_path / "rec.json"
    reconciliation.reconcile(years or synth.years(), llm=llm, out_path=path)
    return reconciliation.load(path)


# ---- validation -----------------------------------------------------------------------------

def test_validation_flags_unit_mixup_and_identical_s2():
    ys = synth.years()
    ys[2].fields["scope1"].value_tco2e = 1_300           # kt read as t
    ys[3].fields["scope2_market"].value_tco2e = ys[3].fields["scope2_location"].value_tco2e
    issues = validation.validate(ys)
    checks = {(i.fiscal_year, i.field, i.check) for i in issues}
    assert (2023, "scope1", "unit") in checks
    assert (2024, "scope2_market", "s2_identical") in checks


def test_validation_scope_sum():
    y = synth.year(2025)
    y.fields["total_reported"] = y.fields["scope1"].model_copy(update={"value_tco2e": 20_000_000})
    assert any(i.check == "scope_sum" for i in validation.check_year(y))
    y.fields["total_reported"] = y.fields["scope1"].model_copy(update={"value_tco2e": 1_200_000 + 456_000 + 9_870_000})
    assert not any(i.check == "scope_sum" for i in validation.check_year(y))


# ---- reconciliation -------------------------------------------------------------------------

def test_reconcile_latest_value_wins_and_history_kept(tmp_path):
    rec = _rec(tmp_path=tmp_path)
    s = rec["series"]["scope1"][2024]
    assert s["value"] == 1_300_000 and s["source_year"] == 2025 and s["restated"]
    assert [h["value"] for h in s["history"]] == [1_234_000, 1_300_000]
    c = [c for c in rec["candidates"] if c["kind"] == "comparative"]
    assert len(c) == 1 and c[0]["label"]["label"] == "unlabelled"


def test_reconcile_labels_from_model_and_structural_events(tmp_path, fake_llm):
    labels = {"labels": [{"candidate_id": "C1", "label": "boundary_change", "explanation": "acquisition",
                          "evidence_year": 2025, "evidence_page": 4},
                         {"candidate_id": "C99", "label": "restatement", "explanation": "unknown id",
                          "evidence_year": None, "evidence_page": None}]}
    llm = fake_llm([json.dumps(labels)])
    rec = _rec(llm=llm, tmp_path=tmp_path)
    assert rec["candidates"][0]["label"]["label"] == "boundary_change"
    assert rec["structural_events"][0]["fiscal_year"] == 2024
    payload = llm.calls[0]["content"][0]["text"]
    assert "1300000" in payload and "metering correction" in payload
    assert rec["series"]["scope1"][2024]["value"] == 1_300_000     # the label never changes a number


# ---- evidence -------------------------------------------------------------------------------

def test_evidence_rates_and_target_delivery(tmp_path):
    ev = evidence.build_evidence(_rec(tmp_path=tmp_path))
    s1 = next(e for e in ev if e["kind"] == "realised_rate" and e["series"] == "s1")
    assert s1["first_value"] == 1_400_000 and s1["last_value"] == 1_200_000
    assert s1["linear_rate"] == pytest.approx(-200_000 / 1_400_000 / 4)
    t = next(e for e in ev if e["kind"] == "target_delivery" and e["scope_coverage"] == "S1+2")
    assert t["series"] == "s12_market" and "ASSUMPTION" in t["note"]
    assert t["base_value"] == 1_800_000 and t["target_value"] == pytest.approx(900_000)
    assert t["required_to_date"] == pytest.approx(0.5 * 4 / 9)
    assert t["achieved_to_date"] == pytest.approx(1 - 1_410_000 / 1_800_000)
    assert [e["id"] for e in ev] == [f"E{i}" for i in range(1, len(ev) + 1)]


def test_parse_coverage():
    assert evidence.parse_coverage("Scope 3 category 11")[0] == "s3_11"
    assert evidence.parse_coverage("Scope 1 and 2")[0] == "s12_market"
    assert evidence.parse_coverage("S1+2+3")[0] == "s123_market"
    assert evidence.parse_coverage("water")[0] is None


# ---- adapter --------------------------------------------------------------------------------

def test_money_units():
    assert to_eur(12.5, "EUR bn") == (12.5e9, "EUR")
    assert to_eur(100, "USD million")[1] == "USD"
    assert to_eur(5, "%") == (None, None)
    assert to_eur(5, "TEUR") == (5e3, "EUR") and to_eur(2, "Mrd. €") == (2e9, "EUR")


def test_german_mass_units():
    from decarbtarget.agent.units import to_tco2e
    assert to_tco2e(1.2, "Mio. t CO2e") == 1.2e6 and to_tco2e(3, "Tsd. t CO2e") == 3e3


def test_history_fills_scope3_gaps(tmp_path):
    rec = _rec(synth.years_with_base_year(), tmp_path=tmp_path)
    ev = evidence.build_evidence(rec)
    vals = adapter.values(adapter.propose(rec, ev, ("cross_sector", "test")))
    case, notes = adapter.build_case(rec, ev, vals)
    h = case["emissions"]["history"]
    assert h[2019]["s1"] == 1_500_000
    assert h[2019]["s3"] == h[2021]["s3"]                      # carried, not zero
    assert any("FY2019: no scope 3 disclosed" in n for n in notes)
    # a category reported only in some years is carried into the others
    ys = synth.years()
    ys[4].fields["s3_4"] = ys[4].fields["s3_1"].model_copy(update={"value_tco2e": 200_000})
    rec = _rec(ys, tmp_path=tmp_path)
    h, notes = adapter.history(rec, "location")
    assert all(h[y]["s3"][4] == 200_000 for y in h)
    assert any("category 4" in n for n in notes)


def test_propose_and_build_case_runs_the_optimiser(tmp_path):
    from decarbtarget import inputs, ladder
    rec = _rec(tmp_path=tmp_path)
    ev = evidence.build_evidence(rec)
    items = adapter.propose(rec, ev, ("cross_sector", "test"))
    vals = adapter.values(items)
    assert vals["region"] == "Germany" and vals["s2_basis"] == "location"
    assert vals["budget_eur"] == pytest.approx(round((300 + 320 + 340 + 360 + 380) / 5 * 1e6 * 5, -6))
    assert vals["trend_rates"]["s1"] == pytest.approx(round((1.2 / 1.4) ** 0.25 - 1, 4))
    assert all(it["status"] == "pending" for it in items)
    for mode in ("trend", "stated"):
        case, _ = adapter.build_case(rec, ev, vals, mode, 1.0)
        assert case["emissions"]["history"][2024]["s1"] == 1_300_000     # restated value
        assert max(case["emissions"]["forecast"]) == 2050
        lad = ladder.build_ladder(inputs.company_from_dict(case))
        assert len(lad) > 5
    re_m = next(m for m in case["measures"] if m["name"].startswith("Renewable"))
    assert re_m["abatement_t"] == pytest.approx(round(456_000 * 0.8 * (1 - 0.78), -2))
    # stated: S1+2 follows the market-based target ratio 900k / 1,410k by 2030
    f = case["emissions"]["forecast"][2030]
    assert (f["s1"] + f["s2"]) / (1_200_000 + 456_000) == pytest.approx(900_000 / 1_410_000)


def test_sda_sector_falls_back(tmp_path):
    rec = _rec(tmp_path=tmp_path)
    ev = evidence.build_evidence(rec)
    vals = adapter.values(adapter.propose(rec, ev, ("cement", "test")))
    case, notes = adapter.build_case(rec, ev, vals)
    assert case["company"]["sector"] == "cross_sector" and any("SDA" in n for n in notes)
    assert any(m["name"] == "Carbon capture and storage" for m in case["measures"])


# ---- decision -------------------------------------------------------------------------------

class FakeChat:
    def __init__(self, turns):
        self.turns, self.seen = list(turns), []

    def chat(self, *, step, system, messages, tools, schema, max_tokens=32000):
        self.seen.append(json.loads(json.dumps(messages, default=str)))
        return self.turns.pop(0)


def _tool(name, args, i="t1"):
    return ChatResult([{"type": "tool_use", "id": i, "name": name, "input": args}], "tool_use", {}, "fake", False)


def _final(d):
    return ChatResult([{"type": "text", "text": json.dumps(d)}], "end_turn", {}, "fake", False)


@pytest.fixture
def box(tmp_path):
    rec = _rec(tmp_path=tmp_path)
    ev = evidence.build_evidence(rec)
    return decision.Toolbox(rec, ev, adapter.propose(rec, ev, ("cross_sector", "test")))


def test_placeholders_are_filled_by_python(box):
    r1 = box.run("R1")
    rid = r1["pick"]
    text, errs, ids = decision.render(f"Costs {{{rid}.cost_eur}} against a realised {{R1.realised_rate_s12_location}}.", box)
    assert errs == [] and ids == [rid, "R1"]
    row = box.lookup(rid)
    assert memo.eur(row["cost_eur"]) in text and "%" in text
    _, errs, _ = decision.render("{R1.1.nonsense} and {E99.value}", box)
    assert len(errs) == 2


def test_bare_numbers_need_matching_unit(box):
    box.run("R1")
    c = decision.Claim(text="Scope 1 fell to 1.2.", refs=["E1"])           # 1.2 without unit: not 1,200,000 t
    assert decision.check_claims([c], box)
    c = decision.Claim(text="Scope 1 fell to 1.2 million t.", refs=["E1"])
    assert decision.check_claims([c], box) == []


def test_numbers_parsing():
    ns = decision.numbers("Cut scope 1 and 2 by 5.7 % a year to 2030, costing 1.3 bn (R1.2, E4, V2.0)")
    assert (5.7, 1, 1.0, True) in ns and (1.3, 1, 1e9, False) in ns and (2030.0, 0, 1.0, False) in ns
    assert len(ns) == 3


def test_decision_loop_checks_numbers(box):
    r1 = box.run("R1")
    row = next(r for r in r1["rows"] if r["id"] == r1["pick"])
    good = {"recommended_run": "R1", "recommended_row": row["id"],
            "rationale": [{"text": f"The pick targets {row['target_year']} at {{{row['id']}.cost_eur}}.",
                           "refs": [row["id"]]}],
            "credibility": "medium",
            "credibility_claims": [{"text": "Scope 1 fell from 1.4 million t to 1.2 million t.", "refs": ["E1"]}],
            "what_must_change": [{"text": "Raise the pace on scope 3.", "refs": ["E6"]}],
            "assumption_dependencies": ["A7", "A11"]}
    bad = json.loads(json.dumps(good))
    bad["credibility_claims"][0]["text"] = "Scope 1 fell by 42 %."
    llm = FakeChat([_tool("run_ladder", {"forecast": "trend", "budget_factor": 1}), _final(bad), _final(good)])
    log = []
    d, flags = decision.decide(llm, box, log=log)
    assert d is not None and flags == [] and d.recommended_row == row["id"]
    shown = decision.render_decision(d, box)
    assert shown["rationale"][0]["template"] == good["rationale"][0]["text"]
    assert log[0]["tool"] == "run_ladder" and not log[0]["error"]
    assert "42%" in llm.seen[-1][-1]["content"]           # the failed claim went back to the model
    llm = FakeChat([_tool("get_evidence", {}), _final(bad), _final(bad)])
    d, flags = decision.decide(llm, box)
    assert len(d.credibility_claims) == 0 and any("dropped" in f for f in flags)


def test_decision_rejects_unknown_row(box):
    box.run("R1")
    d = {"recommended_run": "R1", "recommended_row": "R1.99", "rationale": [], "credibility": "low",
         "credibility_claims": [], "what_must_change": [], "assumption_dependencies": []}
    d, flags = decision.decide(FakeChat([_final(d), _final(d)]), box)
    assert d is None and any("invalid" in f for f in flags)


def test_tool_errors_go_back_to_model(box):
    out = box.call("get_assumptions", {})
    assert out["assumptions"][0]["id"] == "A1"
    with pytest.raises(ValueError):
        box.call("run_ladder", {"forecast": "trend", "budget_factor": 3})


# ---- approval and memo ----------------------------------------------------------------------

def test_approval_merge_and_interactive(tmp_path):
    items = [{"id": "A1", "field": "sector", "value": "x", "unit": "", "basis": "b", "source": "judged", "status": "pending"},
             {"id": "A2", "field": "growth", "value": 0.02, "unit": "", "basis": "b", "source": "assumption", "status": "pending"},
             {"id": "A3", "field": "discount_rate", "value": 0.05, "unit": "", "basis": "b", "source": "assumption", "status": "pending"}]
    answers = iter(["a", "e", "0.01", "r"])
    approval.interactive(items, ask=lambda _: next(answers), say=lambda _: None)
    assert [it["status"] for it in items] == ["approved", "edited", "rejected"]
    assert items[1]["value"] == 0.01 and not approval.approved(items)
    p = tmp_path / "assumptions.yaml"
    approval.save(items, p)
    fresh = [dict(it, status="pending", value=v) for it, v in zip(items, ["x", 0.02, 0.07])]
    merged = approval.merge(fresh, p)
    assert [it["status"] for it in merged] == ["approved", "edited", "pending"]
    assert merged[1]["value"] == 0.01


def test_memo_draft_and_numbers_from_python(box, tmp_path):
    box.all_runs()
    d = decision.python_decision(box)
    res = memo.write(tmp_path, name="Example", rec=box.rec, ev=box.ev, items=box.items, box=box, decision=d,
                     flags=[], usage={"calls": 0})
    text = (tmp_path / "memo.md").read_text()
    assert text.startswith("> **DRAFT – assumptions not approved.**")
    assert res["recommended"]["label"] in text and "## Citations" in text
    assert json.loads((tmp_path / "result.json").read_text())["status"] == "draft"


# ---- uploads and the whole pipeline without a model -----------------------------------------

def test_import_pdfs_and_local_registration(report_pdf, tmp_path):
    up = tmp_path / "up"
    up.mkdir()
    for n in ("report-2023.pdf", "2024.pdf", "AR_2024-2025.pdf", "notes.txt"):
        (up / n).write_bytes(report_pdf.read_bytes())
    got = acquisition.import_pdfs(up, "ex", [2023, 2024, 2025], tmp_path / "data")
    assert sorted(got) == [2023, 2024]
    (tmp_path / "data/reports/ex/2025.pdf").write_bytes(report_pdf.read_bytes())   # dropped in by hand
    m = acquisition.acquire(acquisition.CompanyConfig("Ex", "ex"), [2023, 2024, 2025], data_dir=tmp_path / "data")
    assert m["gaps"] == [] and m["years"]["2025"]["source"] == "local"


def test_run_agent_end_to_end_without_model(report_pdf, tmp_path, monkeypatch):
    from decarbtarget.agent.run import run_agent
    up = tmp_path / "uploads"
    up.mkdir()
    sha = pdf.sha256(report_pdf)
    ext = tmp_path / "data/extracted/example_industries"
    ext.mkdir(parents=True)
    for y in synth.years():
        (up / f"{y.fiscal_year}.pdf").write_bytes(report_pdf.read_bytes())
        y.pdf_sha256 = sha
        (ext / f"{y.fiscal_year}.json").write_text(y.model_dump_json())
    monkeypatch.chdir(tmp_path)
    a = types.SimpleNamespace(company="Example Industries", companies="none.yaml", years=5, year=None,
                              stage=None, pdf_dir=str(up), interactive=False, budget=None, model=None,
                              strong_model=None, no_llm=True, offline=True)
    import datetime as dt
    monkeypatch.setattr(acquisition, "default_years", lambda n, today=None: [2021, 2022, 2023, 2024, 2025])
    res = run_agent(a)
    out = tmp_path / "out/example_industries"
    assert (out / "memo.md").exists() and (out / "assumptions.yaml").exists()
    assert res["status"] == "draft" and res["recommended"] is not None
    assert set(res["runs"]) == {"R1", "R2", "R3", "R4", "R5", "R6"}
    # approve everything in the file, rerun: final memo
    items = approval.load(out / "assumptions.yaml")
    approval.save([dict(it, status="approved") for it in items], out / "assumptions.yaml")
    a.budget = 2e9
    res = run_agent(a)
    assert res["status"] == "final" and res["runs"]["R1"]["cost_limit_eur"] == 2e9
    assert not (out / "memo.md").read_text().startswith("> **DRAFT")
    a.budget = None                                   # the --budget edit persists in assumptions.yaml
    res = run_agent(a)
    assert res["runs"]["R1"]["cost_limit_eur"] == 2e9 and res["status"] == "final"
    _ = dt


# ---- evaluation -----------------------------------------------------------------------------

def test_eval_metrics(tmp_path):
    ys = synth.years()
    gold = {"scope1": {"value": 1.2, "unit": "Mt CO2e", "page": 4},
            "scope2_market": {"value": 211, "unit": "kt CO2e", "page": 3},
            "scope3_total": {"value": 9_870_000, "unit": "t CO2e", "page": 4},
            "main_target": {"scope_coverage": "S1+2", "base_year": 2021, "target_year": 2030, "reduction_pct": 50}}
    rows = metrics.score_year(ys[-1], gold)
    by = {r["field"]: r for r in rows}
    assert by["scope1"]["correct"] and by["scope2_market"]["correct"]        # 210k vs 211k is within 1 %
    assert by["scope2_market"]["page_ok"] is False and by["scope1"]["page_ok"] is True
    assert by["target.base_year"]["correct"] and by["target.reduction_pct"]["correct"]
    rec = _rec(tmp_path=tmp_path)
    assert metrics.restatement_pr(rec, [{"field": "scope1", "fiscal_year": 2024},
                                        {"field": "scope3_total", "fiscal_year": 2023}]) == (1.0, 0.5)
    other = synth.years()
    other[0].fields["scope1"].value_tco2e = 1
    assert metrics.stability([ys, ys]) == 1.0 and metrics.stability([ys, other]) < 1.0
    assert "main_target" in eval_cli.template("X", [2024, 2025])


def test_baseline_scoring(fake_llm):
    gold = {"years": {2025: {"scope1": {"value": 1_200_000, "unit": "t CO2e", "page": 4}}}}
    ans = {"values": [{"field": "scope1", "fiscal_year": 2025, "value": 1.5, "unit": "Mt CO2e", "source": "report"}]}
    rows = eval_cli.baseline(fake_llm([json.dumps(ans)]), "Example", gold)
    assert rows == [{"fiscal_year": 2025, "field": "scope1", "correct": False, "cited": False}]
    _ = ParseResult
