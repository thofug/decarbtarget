"""``decarbtarget annotate`` and ``decarbtarget eval``.

Gold files live in ``eval/gold/<slug>.yaml`` and results in ``eval/results.md``; both are
git-ignored because they name companies. ``--anonymise`` labels them A, B, C so the table can
be copied into the README."""

from __future__ import annotations

import json
from pathlib import Path

import yaml
from pydantic import BaseModel

from decarbtarget.agent import acquisition, reconciliation
from decarbtarget.agent.extraction import extract_year, load_year
from decarbtarget.agent.llm import ClaudeLLM, usage_summary

from . import metrics

GOLD = Path("eval/gold")
RESULTS = Path("eval/results.md")
DATA = Path("data")


def template(name: str, years: list[int]) -> str:
    def num():
        return {"value": None, "unit": "t CO2e", "page": None}
    body = {"company": name, "years": {y: {"scope1": num(), "scope2_market": num(), "scope3_total": num(),
                                           "main_target": {"scope_coverage": None, "base_year": None,
                                                           "target_year": None, "reduction_pct": None}}
                                       for y in years},
            "restatements": [{"field": "scope1", "fiscal_year": None, "reported_in": None, "value": None,
                              "unit": "t CO2e"}]}
    return ("# Gold annotation. Fill each value as printed in that year's report (value, unit as printed,\n"
            "# physical PDF page counted from 1). Leave null where the report gives nothing.\n"
            "# restatements: every earlier-year value a later report changed (field, the year it belongs to,\n"
            "# the report year that changed it). Fill this by hand, without looking at the agent's output.\n"
            + yaml.safe_dump(body, sort_keys=False))


def annotate(a) -> None:
    cfg = acquisition.load_companies(Path(a.companies)).get(a.company.lower())
    slug = cfg.slug if cfg else acquisition.slugify(a.company)
    path = GOLD / f"{slug}.yaml"
    if path.exists():
        raise SystemExit(f"{path} exists; edit it or delete it first")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(template(cfg.name if cfg else a.company, acquisition.default_years(a.years)))
    print(f"wrote {path}")


class BaselineValue(BaseModel):
    field: str
    fiscal_year: int
    value: float | None
    unit: str
    source: str   # where the number comes from; '' if the model cannot say


class BaselineAnswer(BaseModel):
    values: list[BaselineValue]


BASELINE_SYSTEM = ("Answer from your own knowledge. Give each value with its unit and the exact source "
                   "(report and page). Use null if you do not know.")


def baseline(llm, name: str, gold: dict) -> list[dict]:
    """LLM alone, no tools, no document: how many numbers are wrong or uncited."""
    fields = [(int(fy), f) for fy, g in gold["years"].items() for f in metrics.NUM_FIELDS
              if (g.get(f) or {}).get("value") is not None]
    if not fields:
        return []
    q = (f"Give {name}'s greenhouse gas emissions as reported in its sustainability reports: "
         + "; ".join(f"{f} for fiscal year {fy}" for fy, f in fields) + ". Fields: scope1, scope2_market "
         "(market-based scope 2), scope3_total.")
    res = llm.parse(step="baseline", system=BASELINE_SYSTEM, schema=BaselineAnswer,
                    content=[{"type": "text", "text": q}], key_parts=["baseline", name, fields])
    ans = {(v.fiscal_year, v.field): v for v in BaselineAnswer.model_validate_json(res.text).values}
    from decarbtarget.agent.units import to_tco2e
    rows = []
    for fy, f in fields:
        g = metrics.gold_value(gold["years"][fy][f])
        v = ans.get((fy, f))
        pv = None if v is None else to_tco2e(v.value, v.unit)
        rows.append({"fiscal_year": fy, "field": f, "correct": metrics.close(pv, g),
                     "cited": bool(v and v.source.strip() and "page" in v.source.lower())})
    return rows


def _fmt(x, pct=True) -> str:
    return "–" if x is None else (f"{x * 100:.0f} %" if pct else f"{x:.2f}")


def eval(a) -> None:
    files = [GOLD / f"{acquisition.slugify(c)}.yaml" for c in a.company] if a.company else sorted(GOLD.glob("*.yaml"))
    if not files:
        raise SystemExit(f"no gold files in {GOLD}; run `decarbtarget annotate --company NAME` first")
    lines = ["# Evaluation", "",
             "| Company | Fields | Field accuracy | Citation page | Quote verified | Restatement P / R | "
             f"Stability ({a.runs} runs) | Baseline wrong | Baseline uncited | Cost USD |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for i, path in enumerate(files):
        gold = yaml.safe_load(path.read_text())
        slug = path.stem
        label = f"Company {chr(65 + i)}" if a.anonymise else gold["company"]
        usage = Path("eval") / "usage" / f"{slug}.jsonl"
        llm = ClaudeLLM(cache_dir=Path(".cache"), usage_log=usage, offline=a.offline)
        man = json.loads((DATA / "reports" / slug / "manifest.json").read_text())
        rows, runs = [], [[] for _ in range(a.runs)]
        for fy, g in sorted(gold["years"].items()):
            fy = int(fy)
            e = man["years"].get(str(fy), {})
            if e.get("status") != "ok":
                rows += metrics.score_year(None, g)
                continue
            pdf_path = DATA / "reports" / slug / f"{fy}.pdf"
            p = DATA / "extracted" / slug / f"{fy}.json"
            y0 = load_year(p) if p.exists() else extract_year(pdf_path, slug, fy, e["url"], llm, out_dir=p.parent)
            rows += metrics.score_year(y0, g)
            runs[0].append(y0)
            for r in range(1, a.runs):
                runs[r].append(extract_year(pdf_path, slug, fy, e["url"], llm, run=r))
        rpath = DATA / "reconciled" / f"{slug}.json"
        rec = reconciliation.load(rpath) if rpath.exists() else reconciliation.reconcile(runs[0], llm=llm)
        p_, r_ = metrics.restatement_pr(rec, gold.get("restatements") or [])
        base = baseline(llm, gold["company"], gold) if a.baseline else []
        cost = usage_summary(usage)["cost_usd"]
        lines.append(f"| {label} | {len(rows)} | {_fmt(metrics.share(rows, 'correct'))} | "
                     f"{_fmt(metrics.share(rows, 'page_ok'))} | {_fmt(metrics.share(rows, 'quote_ok'))} | "
                     f"{_fmt(p_)} / {_fmt(r_)} | {_fmt(metrics.stability(runs))} | "
                     f"{_fmt(1 - metrics.share(base, 'correct')) if base else '–'} | "
                     f"{_fmt(1 - metrics.share(base, 'cited')) if base else '–'} | {cost:.2f} |")
    lines += ["", "Field accuracy: numbers within 1 % of gold, years exact. Citation page: cited page equals the "
              "gold page. Quote verified: quote and number found on the cited page by Python. Stability: share of "
              "values identical across runs. Baseline: the same model without document or tools."]
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
