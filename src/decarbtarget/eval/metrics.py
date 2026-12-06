"""Metrics: field accuracy, citation accuracy, restatement precision/recall, stability.

Numbers count as correct within 1 % of the gold value (after unit conversion on both sides);
years must match exactly. Why 1 %: reports round differently in tables and text, and a 1 %
error does not change any rung of the ladder."""

from __future__ import annotations

from decarbtarget.agent.evidence import parse_coverage
from decarbtarget.agent.models import ReportYear
from decarbtarget.agent.units import to_tco2e

NUM_FIELDS = ("scope1", "scope2_market", "scope3_total")
TOL = 0.01
NOT_RESTATEMENT = {"real_change", "extraction_error"}


def close(a: float | None, b: float | None, tol: float = TOL) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol * max(abs(b), 1e-9)


def gold_value(g: dict | None) -> float | None:
    if not g or g.get("value") is None:
        return None
    return to_tco2e(g["value"], g.get("unit") or "t CO2e")


def _main_target(y: ReportYear, gold: dict):
    ts = y.extraction.targets
    if not ts:
        return None
    key = parse_coverage(gold.get("scope_coverage") or "")[0]
    same = [t for t in ts if parse_coverage(t.scope_coverage)[0] == key and t.target_year == gold.get("target_year")]
    same = same or [t for t in ts if parse_coverage(t.scope_coverage)[0] == key]
    return same[0] if same else ts[0]


def score_year(y: ReportYear | None, gold: dict) -> list[dict]:
    """One row per gold field: correct, cited (page given and matched), quote verified."""
    rows = []
    for name in NUM_FIELDS:
        g = gold.get(name)
        if g is None or (g.get("value") is None and g.get("page") is None):
            continue
        f = None if y is None else y.fields.get(name)
        pv = None if f is None else f.value_tco2e
        c = None if f is None else f.citation
        rows.append({"field": name, "kind": "number", "gold": gold_value(g), "pred": pv,
                     "correct": close(pv, gold_value(g)),
                     "page_ok": None if g.get("page") is None or c is None else c.page == int(g["page"]),
                     "quote_ok": None if c is None else bool(c.quote_found and c.value_found is not False)})
    gt = gold.get("main_target") or {}
    if gt.get("target_year"):
        t = None if y is None else _main_target(y, gt)
        for k in ("base_year", "target_year"):
            rows.append({"field": f"target.{k}", "kind": "year", "gold": gt.get(k),
                         "pred": None if t is None else getattr(t, k), "correct": t is not None and getattr(t, k) == gt.get(k),
                         "page_ok": None, "quote_ok": None})
        rows.append({"field": "target.reduction_pct", "kind": "number", "gold": gt.get("reduction_pct"),
                     "pred": None if t is None else t.reduction_pct,
                     "correct": t is not None and close(t.reduction_pct, gt.get("reduction_pct")),
                     "page_ok": None, "quote_ok": None})
    return rows


def restatement_pr(rec: dict, gold: list[dict]) -> tuple[float | None, float | None]:
    pred = {(c["field"], int(c["fiscal_year"])) for c in rec["candidates"]
            if c["kind"] == "comparative" and c["label"]["label"] not in NOT_RESTATEMENT}
    truth = {(g["field"], int(g["fiscal_year"])) for g in gold if g.get("fiscal_year")}
    p = len(pred & truth) / len(pred) if pred else None
    r = len(pred & truth) / len(truth) if truth else None
    return p, r


def stability(runs: list[list[ReportYear]]) -> float | None:
    """Share of (year, field) values identical across all runs."""
    if len(runs) < 2:
        return None
    by = [{(y.fiscal_year, k): f.value_tco2e for y in r for k, f in y.fields.items()} for r in runs]
    keys = set().union(*by)
    same = sum(all(close(b.get(k), by[0].get(k), 1e-9) for b in by[1:]) for k in keys)
    return same / len(keys) if keys else None


def share(rows: list[dict], key: str) -> float | None:
    v = [r[key] for r in rows if r[key] is not None]
    return sum(v) / len(v) if v else None
