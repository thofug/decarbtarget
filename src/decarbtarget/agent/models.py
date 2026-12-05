"""Data model for one report year.

Two layers:

- ``*Extraction`` classes are what the model returns (structured output). Values come as
  reported: number plus unit, with a physical PDF page and a verbatim quote. The model does no
  unit conversion and no arithmetic.
- ``ReportYear`` is what the pipeline stores: the extraction plus Python-made fields (values in
  tCO2e, original page numbers, citation checks, flags).

Structured outputs need closed objects, so scope 3 categories are a list, not a dict.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Confidence = Literal["high", "medium", "low"]
Framework = Literal["GRI", "ESRS", "other"]


class Citation(BaseModel):
    page: int = Field(description="Physical page number in the PDF you were given, counted from 1 "
                                  "(not the printed page label).")
    quote: str = Field(description="Verbatim text from that page that contains the value, at most 200 "
                                   "characters. Copy exactly, including number formatting.")


class ReportedValue(BaseModel):
    value: float | None = Field(description="The number exactly as printed, without thousands separators. "
                                            "null if the report does not disclose it.")
    unit: str = Field(description="Unit as printed, e.g. 't CO2e', 'kt CO2e', 'Mt CO2e', 'million t CO2e'.")
    citation: Citation | None
    confidence: Confidence
    note: str = Field(description="Boundary, method or restatement remarks from the report; empty if none.")


class Scope3Category(BaseModel):
    category: int = Field(description="GHG Protocol scope 3 category number, 1 to 15.")
    reported: ReportedValue


class IntensityMetric(BaseModel):
    name: str
    value: float
    unit: str
    citation: Citation
    confidence: Confidence


class TargetDisclosure(BaseModel):
    scope_coverage: str = Field(description="e.g. 'S1+2', 'S3 cat 1', 'S3 cat 11', 'S1+2+3'.")
    base_year: int | None
    base_year_value: ReportedValue | None
    target_year: int
    reduction_pct: float | None = Field(description="Reduction as printed, in percent (e.g. 42 for 42 %).")
    target_type: Literal["absolute", "intensity", "other"]
    sbti_validated: Literal["yes", "no", "unknown"]
    net_zero: bool = Field(description="True if this is a net-zero or climate-neutrality target.")
    citation: Citation
    confidence: Confidence


class Lever(BaseModel):
    name: str = Field(description="e.g. 'renewable electricity share', 'BEV share of deliveries', "
                                  "'suppliers with SBTs'.")
    kpi: str
    value: float
    unit: str
    citation: Citation
    confidence: Confidence


class ClimateCapex(BaseModel):
    value: float = Field(description="Amount as printed.")
    unit: str = Field(description="e.g. 'EUR m', 'EUR bn', '%' of total capex.")
    definition: str = Field(description="e.g. 'EU Taxonomy-aligned capex', 'climate-related investment'.")
    citation: Citation
    confidence: Confidence


class RegionShare(BaseModel):
    region: str
    value: float
    unit: str = Field(description="'%' or a currency amount unit as printed.")
    citation: Citation


class CompanyProfile(BaseModel):
    revenue: ReportedValue | None = Field(description="Group revenue; unit is the currency unit as printed.")
    employees: ReportedValue | None = Field(description="Headcount or FTE; unit 'employees' or 'FTE'.")
    headquarters_country: str | None
    industry: str = Field(description="Industry in a few words, as the report describes the business.")
    revenue_by_region: list[RegionShare]


class RestatementNote(BaseModel):
    text: str = Field(description="What the report says was restated, recalculated or changed in "
                                  "boundary or method, and for which years.")
    citation: Citation


class Comparative(BaseModel):
    field: Literal["scope1", "scope2_location", "scope2_market", "scope3_total", "total_reported",
                   "scope3_category"]
    category: int | None = Field(description="Scope 3 category number if field is scope3_category, else null.")
    fiscal_year: int = Field(description="The earlier year this printed value belongs to.")
    reported: ReportedValue
    restated: bool = Field(description="True if the report marks this earlier-year value as restated or "
                                       "recalculated.")


class YearExtraction(BaseModel):
    """What the model returns for one report."""
    fiscal_year: int
    framework: Framework
    company_profile: CompanyProfile
    scope1: ReportedValue
    scope2_location: ReportedValue
    scope2_market: ReportedValue
    scope3_total: ReportedValue
    scope3_by_category: list[Scope3Category]
    total_reported: ReportedValue | None = Field(description="Total GHG emissions if the report prints one.")
    intensity_metrics: list[IntensityMetric]
    targets: list[TargetDisclosure]
    levers: list[Lever]
    climate_capex: list[ClimateCapex]
    restatement_notes: list[RestatementNote]
    comparatives: list[Comparative] = Field(description="Values for earlier years printed in this report "
                                                        "(prior-year columns, base-year values), as printed.")


# ---- stored per year (Python-made fields) --------------------------------------------------

class CheckedCitation(BaseModel):
    page: int                       # physical page in the original PDF
    page_label: str | None = None   # printed label, if the PDF has labels
    quote: str
    quote_found: bool               # quote occurs on that page (normalised text match)
    value_found: bool | None = None  # the reported number occurs on that page


class Field_(BaseModel):
    """One numeric field after Python processing."""
    reported_value: float | None
    reported_unit: str
    value_tco2e: float | None       # None if not disclosed or unit not recognised
    citation: CheckedCitation | None
    confidence: Confidence
    note: str = ""


class ReportYear(BaseModel):
    company_slug: str
    fiscal_year: int
    framework: Framework
    source_url: str
    pdf_sha256: str
    pages_sent: list[int]           # original physical pages the model saw
    fields: dict[str, Field_]       # scope1, scope2_location, scope2_market, scope3_total, total_reported, s3_<n>
    comparatives: list[dict] = []   # {"field", "fiscal_year", "restated", "value": Field_ as dict}
    extraction: YearExtraction      # raw model output, for audit
    flags: list[str] = []
