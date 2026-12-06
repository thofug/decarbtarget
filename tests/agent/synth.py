"""Synthetic report years for pipeline tests (made-up company, no real data)."""

from __future__ import annotations

from decarbtarget.agent.models import (
    CheckedCitation,
    Field_,
    ReportYear,
    YearExtraction,
)

S1 = {2021: 1_400_000, 2022: 1_350_000, 2023: 1_300_000, 2024: 1_234_000, 2025: 1_200_000}
S2L = {2021: 600_000, 2022: 560_000, 2023: 520_000, 2024: 480_000, 2025: 456_000}
S2M = {2021: 400_000, 2022: 340_000, 2023: 290_000, 2024: 240_000, 2025: 210_000}
C1 = {2021: 7_000_000, 2022: 6_800_000, 2023: 6_500_000, 2024: 6_300_000, 2025: 6_100_000}
C11 = {2021: 4_500_000, 2022: 4_300_000, 2023: 4_100_000, 2024: 3_900_000, 2025: 3_770_000}


def _cit(page=4, quote="q"):
    return {"page": page, "quote": quote}


def _rv(v, unit="t CO2e", page=4):
    return {"value": v, "unit": unit, "citation": _cit(page, f"{v:,.0f}" if v else "n/a"),
            "confidence": "high", "note": ""}


def _f(v):
    return Field_(reported_value=v, reported_unit="t CO2e", value_tco2e=v,
                  citation=CheckedCitation(page=4, quote=f"{v:,.0f}", quote_found=True, value_found=True),
                  confidence="high")


def extraction(fy: int, s1=None, comparatives=(), notes=()) -> dict:
    s1 = S1[fy] if s1 is None else s1
    return {
        "fiscal_year": fy, "framework": "ESRS" if fy >= 2024 else "GRI",
        "company_profile": {"revenue": _rv(12000 + 500 * (fy - 2021), "EUR million", 2),
                            "employees": _rv(41000, "employees", 2), "headquarters_country": "Germany",
                            "industry": "industrial machinery and components",
                            "revenue_by_region": [{"region": "Europe", "value": 55, "unit": "%", "citation": _cit(2)},
                                                  {"region": "Americas", "value": 25, "unit": "%", "citation": _cit(2)},
                                                  {"region": "Asia", "value": 20, "unit": "%", "citation": _cit(2)}]},
        "scope1": _rv(s1), "scope2_location": _rv(S2L[fy]), "scope2_market": _rv(S2M[fy]),
        "scope3_total": _rv(C1[fy] + C11[fy]),
        "scope3_by_category": [{"category": 1, "reported": _rv(C1[fy])}, {"category": 11, "reported": _rv(C11[fy])}],
        "total_reported": None, "intensity_metrics": [],
        "targets": [
            {"scope_coverage": "S1+2", "base_year": 2021, "base_year_value": None, "target_year": 2030,
             "reduction_pct": 50, "target_type": "absolute", "sbti_validated": "yes", "net_zero": False,
             "citation": _cit(5, "50 % by 2030"), "confidence": "high"},
            {"scope_coverage": "S3", "base_year": 2021, "base_year_value": None, "target_year": 2030,
             "reduction_pct": 25, "target_type": "absolute", "sbti_validated": "yes", "net_zero": False,
             "citation": _cit(5, "25 % by 2030"), "confidence": "high"},
            {"scope_coverage": "S1+2+3", "base_year": 2021, "base_year_value": None, "target_year": 2045,
             "reduction_pct": 90, "target_type": "absolute", "sbti_validated": "no", "net_zero": True,
             "citation": _cit(5, "net zero by 2045"), "confidence": "high"}],
        "levers": [{"name": "renewable electricity share", "kpi": "share of electricity from renewables",
                    "value": 50 + 7 * (fy - 2021), "unit": "%", "citation": _cit(5), "confidence": "high"}],
        "climate_capex": [{"value": 300 + 20 * (fy - 2021), "unit": "EUR million",
                           "definition": "EU Taxonomy-aligned capex", "citation": _cit(5), "confidence": "high"}],
        "restatement_notes": [{"text": t, "citation": _cit(4)} for t in notes],
        "comparatives": list(comparatives),
    }


def year(fy: int, **kw) -> ReportYear:
    x = YearExtraction.model_validate(extraction(fy, **kw))
    fields = {"scope1": _f(x.scope1.value), "scope2_location": _f(S2L[fy]), "scope2_market": _f(S2M[fy]),
              "scope3_total": _f(C1[fy] + C11[fy]), "s3_1": _f(C1[fy]), "s3_11": _f(C11[fy])}
    comps = [{"field": f"s3_{c['category']}" if c["field"] == "scope3_category" else c["field"],
              "fiscal_year": c["fiscal_year"], "restated": c["restated"],
              "value": _f(c["reported"]["value"]).model_dump()} for c in kw.get("comparatives", ())]
    return ReportYear(company_slug="example", fiscal_year=fy, framework=x.framework, source_url="file://x",
                      pdf_sha256=f"sha{fy}", pages_sent=list(range(1, 7)), fields=fields, comparatives=comps,
                      extraction=x)


def years() -> list[ReportYear]:
    """Five years; the FY2025 report restates FY2024 scope 1 (1,234,000 -> 1,300,000)."""
    out = [year(fy) for fy in (2021, 2022, 2023, 2024)]
    out.append(year(2025, comparatives=[{"field": "scope1", "category": None, "fiscal_year": 2024,
                                         "reported": _rv(1_300_000), "restated": True}],
                    notes=["FY2024 scope 1 restated after a metering correction."]))
    return out


def years_with_base_year() -> list[ReportYear]:
    """As ``years()``, and the FY2021 report prints FY2019 base-year values for scopes 1 and 2 only
    (no scope 3), as many reports do."""
    out = years()
    comps = [{"field": f, "category": None, "fiscal_year": 2019, "reported": _rv(v), "restated": False}
             for f, v in (("scope1", 1_500_000), ("scope2_location", 650_000), ("scope2_market", 450_000))]
    out[0] = year(2021, comparatives=comps)
    return out
