import json

from decarbtarget.agent import acquisition, pdf
from decarbtarget.agent.extraction import consistency_errors, extract_year, load_year
from decarbtarget.agent.llm import ClaudeLLM, cost_usd, usage_summary
from decarbtarget.agent.models import YearExtraction
from decarbtarget.agent.units import factor_to_t, to_tco2e


def test_units():
    assert to_tco2e(1.2, "Mt CO2e") == 1.2e6
    assert to_tco2e(450, "kt CO₂e") == 450e3
    assert to_tco2e(3.5, "million tonnes CO2e") == 3.5e6
    assert to_tco2e(1000, "t CO2e") == 1000
    assert factor_to_t("EUR million") is None
    assert to_tco2e(None, "t CO2e") is None


def test_citation_checks(report_pdf):
    assert pdf.quote_on_page(report_pdf, 4, "Scope 2 (market-based)   210,000")
    assert not pdf.quote_on_page(report_pdf, 3, "Scope 2 (market-based)")
    assert pdf.value_on_page(report_pdf, 4, 9870000)
    assert pdf.value_on_page(report_pdf, 4, 9870001) is False
    assert "1.234.000" in pdf.number_variants(1234000)


def test_subset_keeps_page_mapping(report_pdf, tmp_path):
    sub = tmp_path / "sub.pdf"
    sub.write_bytes(pdf.subset_pdf(report_pdf, [4, 5]))
    assert pdf.page_count(sub) == 2
    assert "Scope 1" in pdf.page_text(str(sub), 1)


def test_extract_year_happy_path(report_pdf, extraction_json, fake_llm, tmp_path):
    llm = fake_llm([extraction_json])
    y = extract_year(report_pdf, "example", 2025, "file://local", llm, out_dir=tmp_path)
    assert y.fields["scope1"].value_tco2e == 1_234_000
    assert y.fields["s3_11"].value_tco2e == 3_770_000
    assert all(f.citation.quote_found and f.citation.value_found for f in y.fields.values())
    assert y.flags == []
    assert load_year(tmp_path / "2025.json").fields["scope2_market"].value_tco2e == 210_000
    assert len(llm.calls) == 1


def test_retry_once_on_failed_check(report_pdf, extraction_json, fake_llm):
    wrong = json.loads(extraction_json)
    wrong["fiscal_year"] = 2024
    llm = fake_llm([json.dumps(wrong), extraction_json])
    y = extract_year(report_pdf, "example", 2025, "u", llm)
    assert len(llm.calls) == 2
    assert "fiscal_year is 2024" in llm.calls[1]["content"][1]["text"]
    assert y.fiscal_year == 2025 and y.flags == []


def test_flags_wrong_citation(report_pdf, extraction_json, fake_llm):
    x = json.loads(extraction_json)
    x["scope1"]["citation"]["page"] = 3          # value is on page 4
    x["scope1"]["value"] = 1235000               # and the number is off
    y = extract_year(report_pdf, "example", 2025, "u", fake_llm([json.dumps(x)]))
    assert any("scope1: quote not found" in f for f in y.flags)
    assert any("scope1: value 1235000" in f for f in y.flags)


def test_consistency_errors(extraction_json):
    x = YearExtraction.model_validate_json(extraction_json)
    assert consistency_errors(x, 2025, 5) == []
    assert any("outside" in e for e in consistency_errors(x, 2025, 3))


def test_acquire_from_config(report_pdf, tmp_path):
    cfg = acquisition.CompanyConfig(name="Example", slug="example",
                                    reports={y: report_pdf.resolve().as_uri() for y in (2023, 2024, 2025)})
    m = acquisition.acquire(cfg, [2021, 2022, 2023, 2024, 2025], data_dir=tmp_path)
    assert m["gaps"] == ["2021", "2022"]
    assert m["years"]["2025"]["pages"] == 5 and m["years"]["2025"]["source"] == "config"
    assert (tmp_path / "reports" / "example" / "2024.pdf").exists()


def test_acquire_needs_three_years(report_pdf, tmp_path):
    cfg = acquisition.CompanyConfig(name="Example", slug="example", reports={2025: report_pdf.resolve().as_uri()})
    try:
        acquisition.acquire(cfg, [2023, 2024, 2025], data_dir=tmp_path)
    except RuntimeError as e:
        assert "only 1 of 3" in str(e)
    else:
        raise AssertionError("expected RuntimeError")


def test_default_years():
    import datetime as dt
    assert acquisition.default_years(5, dt.date(2026, 12, 5)) == [2021, 2022, 2023, 2024, 2025]
    assert acquisition.default_years(5, dt.date(2026, 3, 1)) == [2020, 2021, 2022, 2023, 2024]


def test_llm_cache_and_offline(tmp_path):
    key_dir = tmp_path / "llm"
    llm = ClaudeLLM(cache_dir=tmp_path, usage_log=tmp_path / "usage.jsonl", offline=True)
    try:
        llm.parse(step="extraction", system="s", content=[], schema=YearExtraction, key_parts=["k"])
    except RuntimeError as e:
        assert "offline" in str(e)
    assert not key_dir.exists()
    assert usage_summary(tmp_path / "usage.jsonl")["calls"] == 0
    assert round(cost_usd("claude-sonnet-5-5", {"input_tokens": 1e6, "output_tokens": 1e5}), 2) == 3.0
