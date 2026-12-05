"""Step 3: deterministic plausibility checks on the extracted years (no LLM).

Each check returns issues with a severity. ``error`` means a value is probably wrong (unit
mix-up, citation not found); ``warning`` means a value needs a look (sums off, big jumps);
``info`` records a gap that later becomes an assumption.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .models import ReportYear

SUM_TOL = 0.01      # scope sum vs reported total
JUMP = 0.40         # year-on-year change that needs an explanation
UNIT_BAND = (500.0, 2000.0)   # ratio between years that looks like a t/kt mix-up

CORE = ("scope1", "scope2_location", "scope2_market", "scope3_total")


@dataclass
class Issue:
    fiscal_year: int
    field: str
    severity: str        # error | warning | info
    check: str
    message: str

    def as_dict(self) -> dict:
        return asdict(self)


def _v(y: ReportYear, name: str) -> float | None:
    f = y.fields.get(name)
    return None if f is None else f.value_tco2e


def check_year(y: ReportYear) -> list[Issue]:
    out: list[Issue] = []
    fy = y.fiscal_year
    for name in CORE:
        if _v(y, name) is None:
            out.append(Issue(fy, name, "info", "missing", f"{name} not disclosed or unit not recognised"))
    for name, f in y.fields.items():
        c = f.citation
        if f.reported_value is not None and c is None:
            out.append(Issue(fy, name, "error", "citation", "value without citation"))
        elif c is not None and not c.quote_found:
            out.append(Issue(fy, name, "error", "citation", f"quote not found on page {c.page}"))
        elif c is not None and c.value_found is False:
            out.append(Issue(fy, name, "error", "citation", f"value not found on page {c.page}"))
    s1, s3 = _v(y, "scope1"), _v(y, "scope3_total")
    loc, mkt, tot = _v(y, "scope2_location"), _v(y, "scope2_market"), _v(y, "total_reported")
    if tot and s1 is not None:
        sums = [s1 + s2 + (s3 or 0) for s2 in (loc, mkt) if s2 is not None]
        sums += [s1 + s2 for s2 in (loc, mkt) if s2 is not None]   # some totals exclude scope 3
        if sums and min(abs(s - tot) / tot for s in sums) > SUM_TOL:
            out.append(Issue(fy, "total_reported", "warning", "scope_sum",
                             f"no combination of S1 + S2 (+ S3) matches the reported total {tot:,.0f} t within 1 %"))
    cats = {k: f.value_tco2e for k, f in y.fields.items() if k.startswith("s3_") and f.value_tco2e is not None}
    if s3 and cats:
        cs = sum(cats.values())
        if abs(cs - s3) / s3 > SUM_TOL:
            out.append(Issue(fy, "scope3_total", "warning", "s3_categories",
                             f"scope 3 categories sum to {cs:,.0f} t, total is {s3:,.0f} t"))
    if loc is not None and mkt is not None and loc == mkt and loc > 0:
        out.append(Issue(fy, "scope2_market", "warning", "s2_identical",
                         "location- and market-based scope 2 are identical; check that both were extracted"))
    return out


def check_series(years: list[ReportYear]) -> list[Issue]:
    """Checks across adjacent reported years: unit mix-ups and large jumps."""
    out: list[Issue] = []
    ys = sorted(years, key=lambda y: y.fiscal_year)
    names = sorted({k for y in ys for k in y.fields if k in CORE or k.startswith("s3_")})
    for a, b in zip(ys, ys[1:]):
        for name in names:
            va, vb = _v(a, name), _v(b, name)
            if not va or not vb:
                continue
            r = max(va, vb) / min(va, vb)
            if UNIT_BAND[0] <= r <= UNIT_BAND[1]:
                out.append(Issue(b.fiscal_year, name, "error", "unit",
                                 f"FY{a.fiscal_year} to FY{b.fiscal_year} differ by a factor of {r:,.0f}: "
                                 f"probably t and kt mixed up"))
            elif abs(vb / va - 1) > JUMP:
                out.append(Issue(b.fiscal_year, name, "warning", "jump",
                                 f"change of {vb / va - 1:+.0%} against FY{a.fiscal_year}"))
    return out


def validate(years: list[ReportYear]) -> list[Issue]:
    out = [i for y in years for i in check_year(y)]
    return out + check_series(years)
