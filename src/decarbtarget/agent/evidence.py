"""Step 5: evidence from the reconciled series (pure Python, no LLM).

The decision agent judges the optimiser's ladder against the company's track record, so this
step turns the series into a few numbers with ids (E1, E2, ...):

- realised rate per scope: compound annual rate and linear rate (share of the first year per
  year, the way SBTi states rates),
- delivery against each disclosed absolute target: reduction required by now on a straight
  line from the base year, reduction achieved, and the rate needed from now on,
- lever KPIs, climate capex and intensity metrics as series.

Every item carries the citations of the values it uses.
"""

from __future__ import annotations

import re

from .units import to_tco2e

SERIES = {"s1": ["scope1"], "s2_location": ["scope2_location"], "s2_market": ["scope2_market"],
          "s12_location": ["scope1", "scope2_location"], "s12_market": ["scope1", "scope2_market"],
          "s3": ["scope3_total"]}


def group_series(series: dict, parts: list[str]) -> dict[int, dict]:
    """Sum of fields per year where every part is present: ``{fy: {"value", "citations"}}``."""
    years = set.intersection(*(set(series.get(p, {})) for p in parts)) if parts else set()
    out = {}
    for fy in sorted(years):
        out[fy] = {"value": sum(series[p][fy]["value"] for p in parts),
                   "citations": [{"field": p, "source_year": series[p][fy]["source_year"],
                                  **(series[p][fy]["citation"] or {})} for p in parts]}
    return out


def rates(s: dict[int, dict], last_n: int = 5) -> dict | None:
    """Compound and linear annual rates between the first and last of the latest ``last_n`` years.
    Negative = falling emissions."""
    yrs = sorted(s)[-last_n:]
    if len(yrs) < 2:
        return None
    a, b = yrs[0], yrs[-1]
    va, vb = s[a]["value"], s[b]["value"]
    if va <= 0 or vb < 0:
        return None
    n = b - a
    return {"first_year": a, "last_year": b, "first_value": va, "last_value": vb, "years": n,
            "cagr": (vb / va) ** (1 / n) - 1 if vb > 0 else -1.0, "linear_rate": (vb - va) / va / n,
            "citations": s[a]["citations"] + s[b]["citations"]}


def parse_coverage(text: str) -> tuple[str | None, str]:
    """Map a printed scope coverage to a series key; second item is a note on the choice.
    'S1+2' -> s12_market (ASSUMPTION: market-based), 'S3 cat 1' -> s3_1, 'S3' -> s3."""
    t = text.lower().replace("scope", "s").replace("and", "+").replace("&", "+").replace(",", "+")
    t = re.sub(r"\s+", "", t)
    m = re.search(r"cat(?:egory|egories|\.)?(\d{1,2})", t)
    nums = set(re.findall(r"(?<![\d.])([123])(?![\d])", t.split("cat")[0]))
    if m and ("s3" in t or nums == {"3"}):
        return f"s3_{int(m.group(1))}", ""
    if nums >= {"1", "2", "3"} or "s1+2+3" in t or "s1-3" in t:
        return "s123_market", "ASSUMPTION: scope 2 market-based"
    if nums >= {"1", "2"}:
        return "s12_market", "ASSUMPTION: scope 2 market-based"
    if nums == {"1"}:
        return "s1", ""
    if nums == {"2"}:
        return "s2_market", "ASSUMPTION: market-based"
    if nums == {"3"}:
        return "s3", ""
    return None, f"coverage '{text}' not recognised"


def _series_for(series: dict, key: str) -> dict[int, dict]:
    if key in SERIES:
        return group_series(series, SERIES[key])
    if key == "s123_market":
        return group_series(series, ["scope1", "scope2_market", "scope3_total"])
    if key.startswith("s3_"):
        return group_series(series, [key])
    return {}


def target_delivery(series: dict, t: dict) -> dict:
    key, note = parse_coverage(t["scope_coverage"])
    out = {"scope_coverage": t["scope_coverage"], "series": key, "note": note, "base_year": t["base_year"],
           "target_year": t["target_year"], "reduction_pct": t["reduction_pct"], "net_zero": t["net_zero"],
           "target_type": t["target_type"], "sbti_validated": t["sbti_validated"],
           "target_citation": {"source_year": t["source_year"], **t["citation"]}, "assessed": False}
    if t["target_type"] != "absolute" or key is None or t["base_year"] is None or t["reduction_pct"] is None:
        out["reason"] = "only absolute targets with base year and reduction are assessed"
        return out
    s = _series_for(series, key)
    base = s.get(t["base_year"])
    base_val, base_cit = (base["value"], base["citations"]) if base else (None, [])
    if base_val is None and t.get("base_year_value"):
        bv = t["base_year_value"]
        base_val = to_tco2e(bv.get("value"), bv.get("unit", ""))
        base_cit = [{"field": "target base year value", "source_year": t["source_year"], **(bv.get("citation") or {})}]
    later = [y for y in s if y > t["base_year"]]
    if base_val is None or not later:
        out["reason"] = "no base-year value or no year after the base year"
        return out
    last = max(later)
    span, done = t["target_year"] - t["base_year"], last - t["base_year"]
    target_val = base_val * (1 - t["reduction_pct"] / 100)
    required = t["reduction_pct"] / 100 * done / span
    achieved = 1 - s[last]["value"] / base_val
    left = t["target_year"] - last
    out.update(assessed=True, base_value=base_val, target_value=target_val, last_year=last,
               last_value=s[last]["value"], required_to_date=required, achieved_to_date=achieved,
               on_track_pct=achieved / required * 100 if required > 0 else None,
               required_rate_from_now=((s[last]["value"] - target_val) / base_val / left) if left > 0 else None,
               realised_rate=(base_val - s[last]["value"]) / base_val / done if done > 0 else None,
               citations=base_cit + s[last]["citations"])
    return out


def _by_name(rows: list[dict], name_key: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for r in rows:
        out.setdefault(r[name_key].strip().lower(), []).append(
            {"fiscal_year": r["fiscal_year"], "value": r["value"], "unit": r["unit"],
             "page": r["citation"]["page"], "quote": r["citation"]["quote"]})
    return {k: sorted(v, key=lambda x: x["fiscal_year"]) for k, v in out.items()}


def build_evidence(rec: dict) -> list[dict]:
    series = rec["series"]
    items: list[dict] = []
    for key, parts in SERIES.items():
        r = rates(group_series(series, parts))
        if r:
            items.append({"kind": "realised_rate", "series": key, **r})
    for k in sorted(k for k in series if k.startswith("s3_")):
        r = rates(group_series(series, [k]))
        if r:
            items.append({"kind": "realised_rate", "series": k, **r})
    for t in rec["targets"]:
        items.append({"kind": "target_delivery", **target_delivery(series, t)})
    for name, rows in _by_name(rec["levers"], "name").items():
        items.append({"kind": "lever", "name": name, "series": rows})
    for name, rows in _by_name(rec["capex"], "definition").items():
        items.append({"kind": "capex", "name": name, "series": rows})
    for name, rows in _by_name(rec["intensity"], "name").items():
        items.append({"kind": "intensity", "name": name, "series": rows})
    sev = [i["severity"] for i in rec["issues"]]
    items.append({"kind": "data_quality", "errors": sev.count("error"), "warnings": sev.count("warning"),
                  "gaps": sev.count("info"), "unlabelled_candidates":
                  sum(c["label"]["label"] == "unlabelled" for c in rec["candidates"]),
                  "structural_events": len(rec["structural_events"])})
    for i, it in enumerate(items, 1):
        it["id"] = f"E{i}"
    return items
