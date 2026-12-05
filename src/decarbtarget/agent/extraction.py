"""Step 2: extract one report year into the data model, with page citations.

The model receives the PDF (whole, or the relevant pages if it is too large) and returns a
``YearExtraction``: values as printed, with unit, physical page and verbatim quote. Python then
maps pages back to the original PDF, converts units to tCO2e and checks every citation against
the page text. A schema or consistency failure is retried once with the error message, then
flagged.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ValidationError

from . import pdf
from .llm import LLM
from .models import (
    CheckedCitation,
    Citation,
    Field_,
    ReportedValue,
    ReportYear,
    YearExtraction,
)
from .units import to_tco2e

SYSTEM = """You extract greenhouse gas data from a corporate sustainability report for an audit trail.

Rules:
- Report every value exactly as printed: the number without thousands separators, and the unit as printed. Never convert units, add up, average or derive a value. If the report gives no value, return null and confidence "low".
- Every value needs the physical page number of the PDF you were given (count from 1; ignore printed page labels) and a verbatim quote from that page that contains the number.
- Use the values for the fiscal year asked for. If a table shows several years, take the column for that year. If the report restates an earlier year, mention it in restatement_notes; do not use restated values for the asked year unless the report labels them as that year's value.
- Scope 2: keep location-based and market-based apart. If the report gives only one, put it in its field and leave the other null.
- Scope 3: list every category the report quantifies, with its GHG Protocol number.
- Targets: list every emission target in the report, including net-zero targets, with base year, target year and reduction as printed.
- Levers: KPIs that show progress on decarbonisation levers, e.g. renewable electricity share, share of electric products in sales, suppliers with science-based targets.
- Climate capex: EU Taxonomy-aligned capex or other climate-related investment as printed.
- Comparatives: every earlier-year value the report prints for scope 1, scope 2 (both methods), scope 3 total, scope 3 categories and total emissions, including base-year values; mark restated ones.
- framework: "ESRS" for a CSRD sustainability statement, "GRI" for a GRI-based report, else "other".
- confidence: "high" if the value is printed in a table or sentence clearly for that year and scope, "medium" if you had to choose between candidates, "low" if uncertain."""

FIELDS = ("scope1", "scope2_location", "scope2_market", "scope3_total", "total_reported")


def _instruction(fy: int, note: str = "") -> str:
    t = f"Extract the data for fiscal year {fy}."
    return t + (f"\n\nYour previous answer failed a check: {note}\nFix it and answer again." if note else "")


def consistency_errors(x: YearExtraction, fy: int, n_pages: int) -> list[str]:
    """Checks that trigger the single retry (structure, not plausibility; that is step 3)."""
    errs = []
    if x.fiscal_year != fy:
        errs.append(f"fiscal_year is {x.fiscal_year}, expected {fy}")
    for name in FIELDS:
        v = getattr(x, name)
        if v is not None and v.value is not None and v.citation is None:
            errs.append(f"{name} has a value but no citation")
    for c in _citations(x):
        if not 1 <= c.page <= n_pages:
            errs.append(f"citation page {c.page} outside 1..{n_pages}")
    cats = [c.category for c in x.scope3_by_category]
    if any(not 1 <= k <= 15 for k in cats) or len(cats) != len(set(cats)):
        errs.append(f"scope 3 categories invalid or duplicated: {cats}")
    return errs


def _citations(x: YearExtraction) -> list[Citation]:
    out = []

    def walk(o):
        if isinstance(o, Citation):
            out.append(o)
        elif isinstance(o, BaseModel):
            for k in type(o).model_fields:
                walk(getattr(o, k))
        elif isinstance(o, list):
            for i in o:
                walk(i)
    walk(x)
    return out


def check_citation(path: Path, pages_sent: list[int], c: Citation | None,
                   value: float | None = None) -> CheckedCitation | None:
    if c is None:
        return None
    orig = pages_sent[c.page - 1] if 1 <= c.page <= len(pages_sent) else -1
    return CheckedCitation(page=orig, page_label=pdf.page_label(path, orig) if orig > 0 else None, quote=c.quote,
                           quote_found=pdf.quote_on_page(path, orig, c.quote) if orig > 0 else False,
                           value_found=pdf.value_on_page(path, orig, value) if orig > 0 else None)


def _field(path: Path, pages: list[int], rv: ReportedValue | None) -> Field_ | None:
    if rv is None:
        return None
    return Field_(reported_value=rv.value, reported_unit=rv.unit, value_tco2e=to_tco2e(rv.value, rv.unit),
                  citation=check_citation(path, pages, rv.citation, rv.value), confidence=rv.confidence,
                  note=rv.note)


def build_year(path: Path, slug: str, fy: int, url: str, pages: list[int], x: YearExtraction) -> ReportYear:
    fields: dict[str, Field_] = {}
    for name in FIELDS:
        f = _field(path, pages, getattr(x, name))
        if f is not None:
            fields[name] = f
    for c in x.scope3_by_category:
        fields[f"s3_{c.category}"] = _field(path, pages, c.reported)
    flags = []
    for name, f in fields.items():
        if f.reported_value is not None and f.value_tco2e is None:
            flags.append(f"{name}: unit '{f.reported_unit}' not recognised as a CO2e mass")
        if f.citation is not None and not f.citation.quote_found:
            flags.append(f"{name}: quote not found on page {f.citation.page}")
        if f.citation is not None and f.citation.value_found is False:
            flags.append(f"{name}: value {f.reported_value} not found on page {f.citation.page}")
    comps = []
    for c in x.comparatives:
        name = f"s3_{c.category}" if c.field == "scope3_category" else c.field
        if c.field == "scope3_category" and not c.category:
            continue
        f = _field(path, pages, c.reported)
        comps.append({"field": name, "fiscal_year": c.fiscal_year, "restated": c.restated,
                      "value": f.model_dump()})
    return ReportYear(company_slug=slug, fiscal_year=fy, framework=x.framework, source_url=url,
                      pdf_sha256=pdf.sha256(path), pages_sent=pages, fields=fields, comparatives=comps,
                      extraction=x, flags=flags)


def extract_year(path: Path, slug: str, fy: int, url: str, llm: LLM, out_dir: Path | None = None,
                 run: int = 0) -> ReportYear:
    """Extract one report. Writes ``<out_dir>/<fy>.json`` if ``out_dir`` is given. ``run`` > 0 makes
    an independent repeat (own cache entry) for the stability metric."""
    path = Path(path)
    pages = pdf.pages_to_send(path)
    n = pdf.page_count(path)
    sha = pdf.sha256(path)
    if pages == list(range(1, n + 1)):
        data, name = path.read_bytes(), path.name
    else:
        data, name = pdf.subset_pdf(path, pages), f"{path.stem}_pages.pdf"
        if len(data) > pdf.MAX_BYTES:
            pages = pdf.relevant_pages(path, context=0)[:pdf.MAX_PAGES]
            data = pdf.subset_pdf(path, pages)
    file_id = llm.upload(data, name, f"{sha}:{','.join(map(str, pages))}")
    doc = {"type": "document", "source": {"type": "file", "file_id": file_id},
           "title": f"Report fiscal year {fy}", "cache_control": {"type": "ephemeral"}}
    note, x, flags = "", None, []
    for attempt in range(2):
        res = llm.parse(step="extraction", system=SYSTEM, schema=YearExtraction,
                        content=[doc, {"type": "text", "text": _instruction(fy, note)}],
                        key_parts=[sha, pages, fy, note] + ([f"run{run}"] if run else []))
        try:
            x = YearExtraction.model_validate_json(res.text)
        except ValidationError as e:
            note, x = f"schema validation failed: {e.errors()[:5]}", None
            continue
        errs = consistency_errors(x, fy, len(pages))
        if not errs:
            break
        note = "; ".join(errs)
        if attempt == 1:
            flags.append(f"extraction kept despite failed checks: {note}")
    if x is None:
        raise RuntimeError(f"extraction failed for FY{fy} after retry: {note}")
    year = build_year(path, slug, fy, url, pages, x)
    year.flags = flags + year.flags
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"{fy}.json").write_text(year.model_dump_json(indent=1))
    return year


def load_year(path: Path) -> ReportYear:
    return ReportYear.model_validate(json.loads(Path(path).read_text()))
