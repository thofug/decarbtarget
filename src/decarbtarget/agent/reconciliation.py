"""Step 4: reconcile the years into one series per field.

Python finds the candidates for a discontinuity:

- a later report prints an earlier year's value that differs from what that year's own report
  said (``comparative``),
- a jump of more than 40 % between adjacent years (``jump``),
- a restatement note in a report (``note``).

The model only labels each candidate (restatement, base-year recalculation, boundary change,
method change, real change) and points to the report text that supports the label. Python then
applies fixed rules:

1. The latest report that prints a value for a year wins; every earlier value stays in the
   history with its source.
2. Boundary changes and base-year recalculations become structural events.
3. A candidate without a label (no model, or the model skipped it) keeps rule 1 and is listed
   as unlabelled.

The model never changes a number.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from .llm import LLM
from .models import ReportYear
from .validation import JUMP, Issue, validate

DIFF_TOL = 0.01
Label = Literal["restatement", "base_year_recalculation", "boundary_change", "method_change", "real_change",
                "extraction_error"]
STRUCTURAL = {"boundary_change", "base_year_recalculation"}


class CandidateLabel(BaseModel):
    candidate_id: str
    label: Label
    explanation: str = Field(description="One or two sentences; quote the report where possible.")
    evidence_year: int | None = Field(description="Report year whose text supports the label, if any.")
    evidence_page: int | None = Field(description="Physical page of that text in that report, if any.")


class Labels(BaseModel):
    labels: list[CandidateLabel]


SYSTEM = """You review discontinuities in a company's greenhouse gas time series for an audit trail.
Each candidate shows the values involved, where they come from, and the restatement notes the reports contain.
Label each candidate:
- restatement: a later report corrects an earlier year's value (error fix, better data).
- base_year_recalculation: the base year (and often later years) were recalculated, e.g. under a recalculation policy.
- boundary_change: acquisition, divestment or change in organisational boundary.
- method_change: new emission factors, new calculation method or scope 3 category definition.
- real_change: the emissions really changed (activity, measures); no restatement involved.
- extraction_error: the values cannot both be right and no report text explains the difference.
Base every label on the notes and values given. Do not compute or propose numbers."""


def _value(y: ReportYear, name: str) -> float | None:
    f = y.fields.get(name)
    return None if f is None else f.value_tco2e


def _cit(f: dict | None) -> dict | None:
    c = (f or {}).get("citation")
    return None if c is None else {"page": c["page"], "quote": c["quote"], "quote_found": c["quote_found"]}


def build_series(years: list[ReportYear]) -> dict:
    """``{field: {fy: {"value", "source_year", "citation", "restated", "history": [...]}}}``."""
    obs: dict[str, dict[int, list[dict]]] = {}
    for y in years:
        for name, f in y.fields.items():
            if f.value_tco2e is None:
                continue
            obs.setdefault(name, {}).setdefault(y.fiscal_year, []).append(
                {"source_year": y.fiscal_year, "value": f.value_tco2e, "restated": False,
                 "citation": _cit(f.model_dump())})
        for c in y.comparatives:
            v = c["value"]
            if v.get("value_tco2e") is None or c["fiscal_year"] >= y.fiscal_year:
                continue
            obs.setdefault(c["field"], {}).setdefault(c["fiscal_year"], []).append(
                {"source_year": y.fiscal_year, "value": v["value_tco2e"], "restated": bool(c["restated"]),
                 "citation": _cit(v)})
    series: dict = {}
    for name, by_year in obs.items():
        for fy, lst in by_year.items():
            lst = sorted(lst, key=lambda o: o["source_year"])
            last = lst[-1]
            series.setdefault(name, {})[fy] = {
                "value": last["value"], "source_year": last["source_year"], "citation": last["citation"],
                "restated": last["source_year"] != fy, "history": lst}
    return series


def find_candidates(years: list[ReportYear], series: dict) -> list[dict]:
    out: list[dict] = []
    for name, by_year in series.items():
        for fy, s in by_year.items():
            own = next((o for o in s["history"] if o["source_year"] == fy), None)
            for o in s["history"]:
                if own is None or o is own or own["value"] == 0:
                    continue
                if abs(o["value"] / own["value"] - 1) > DIFF_TOL:
                    out.append({"kind": "comparative", "field": name, "fiscal_year": fy,
                                "original": {"value": own["value"], "source_year": fy, "citation": own["citation"]},
                                "later": {"value": o["value"], "source_year": o["source_year"],
                                          "citation": o["citation"], "marked_restated": o["restated"]}})
        yrs = sorted(by_year)
        for a, b in zip(yrs, yrs[1:]):
            va, vb = by_year[a]["value"], by_year[b]["value"]
            if va and abs(vb / va - 1) > JUMP:
                out.append({"kind": "jump", "field": name, "fiscal_year": b,
                            "from": {"fiscal_year": a, "value": va}, "to": {"fiscal_year": b, "value": vb},
                            "change": round(vb / va - 1, 4)})
    for y in years:
        for n in y.extraction.restatement_notes:
            out.append({"kind": "note", "field": None, "fiscal_year": y.fiscal_year,
                        "text": n.text, "citation": {"page": y.pages_sent[n.citation.page - 1]
                                                     if 1 <= n.citation.page <= len(y.pages_sent) else -1,
                                                     "quote": n.citation.quote}})
    for i, c in enumerate(out, 1):
        c["id"] = f"C{i}"
    return out


def label_candidates(llm: LLM | None, candidates: list[dict], notes: list[dict], key: str) -> dict[str, dict]:
    if llm is None or not candidates:
        return {}
    payload = {"candidates": [c for c in candidates if c["kind"] != "note"], "restatement_notes": notes}
    if not payload["candidates"]:
        return {}
    res = llm.parse(step="reconciliation", system=SYSTEM, schema=Labels,
                    content=[{"type": "text", "text": json.dumps(payload, indent=1)}], key_parts=[key, payload])
    labels = Labels.model_validate_json(res.text).labels
    ids = {c["id"] for c in candidates}
    return {lab.candidate_id: lab.model_dump() for lab in labels if lab.candidate_id in ids}


def _targets(years: list[ReportYear]) -> list[dict]:
    """Targets from all reports; the latest report's version of each (scope, target year) wins."""
    seen: dict[tuple, dict] = {}
    for y in sorted(years, key=lambda y: y.fiscal_year):
        for t in y.extraction.targets:
            d = t.model_dump()
            d["source_year"] = y.fiscal_year
            d["citation"]["page"] = y.pages_sent[t.citation.page - 1] if 1 <= t.citation.page <= len(y.pages_sent) else -1
            seen[(t.scope_coverage.replace(" ", "").lower(), t.target_year, t.net_zero)] = d
    return list(seen.values())


def _orig(y: ReportYear, c) -> dict:
    d = c.model_dump()
    d["page"] = y.pages_sent[c.page - 1] if 1 <= c.page <= len(y.pages_sent) else -1
    return d


def reconcile(years: list[ReportYear], llm: LLM | None = None, out_path: Path | None = None) -> dict:
    years = sorted(years, key=lambda y: y.fiscal_year)
    issues: list[Issue] = validate(years)
    series = build_series(years)
    cands = find_candidates(years, series)
    notes = [c for c in cands if c["kind"] == "note"]
    labels = label_candidates(llm, cands, notes, key=",".join(y.pdf_sha256 for y in years))
    events = []
    for c in cands:
        c["label"] = labels.get(c["id"], {"label": "unlabelled"} if c["kind"] != "note" else {"label": "note"})
        if c["label"]["label"] in STRUCTURAL:
            events.append({"candidate": c["id"], "field": c["field"], "fiscal_year": c["fiscal_year"],
                           "label": c["label"]["label"], "explanation": c["label"].get("explanation", "")})
    latest = years[-1]
    rec = {
        "company_slug": latest.company_slug,
        "years": [y.fiscal_year for y in years],
        "frameworks": {y.fiscal_year: y.framework for y in years},
        "series": series,
        "candidates": cands,
        "structural_events": events,
        "targets": _targets(years),
        "levers": [{**lv.model_dump(), "fiscal_year": y.fiscal_year, "citation": _orig(y, lv.citation)}
                   for y in years for lv in y.extraction.levers],
        "capex": [{**cx.model_dump(), "fiscal_year": y.fiscal_year, "citation": _orig(y, cx.citation)}
                  for y in years for cx in y.extraction.climate_capex],
        "intensity": [{**m.model_dump(), "fiscal_year": y.fiscal_year, "citation": _orig(y, m.citation)}
                      for y in years for m in y.extraction.intensity_metrics],
        "profiles": {y.fiscal_year: y.extraction.company_profile.model_dump() for y in years},
        "issues": [i.as_dict() for i in issues],
        "extraction_flags": {y.fiscal_year: y.flags for y in years},
        "sources": {y.fiscal_year: {"url": y.source_url, "sha256": y.pdf_sha256} for y in years},
    }
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(rec, indent=1, default=str))
    return rec


def load(path: Path) -> dict:
    rec = json.loads(Path(path).read_text())
    rec["series"] = {k: {int(y): v for y, v in s.items()} for k, s in rec["series"].items()}
    rec["profiles"] = {int(k): v for k, v in rec["profiles"].items()}
    return rec
