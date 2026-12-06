"""``decarbtarget agent``: the pipeline driver.

Stages, each writing its result to disk so a later stage can start from there:

1. acquire     data/reports/<slug>/<FY>.pdf + manifest.json (uploads, config, web search)
2. extract     data/extracted/<slug>/<FY>.json
3. reconcile   data/reconciled/<slug>.json (validation issues included)
4. evidence    out/<slug>/evidence.json
5. assumptions out/<slug>/assumptions.yaml (approve in the file or with --interactive)
6. decide      tool loop on the optimiser (skipped with --no-llm)
7. memo        out/<slug>/memo.md and result.json
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from . import acquisition, adapter, approval, decision, evidence, memo, reconciliation
from .extraction import extract_year, load_year
from .llm import ClaudeLLM, usage_summary
from .sector import classify

STAGES = ("acquire", "extract", "reconcile", "evidence", "assumptions", "decide", "memo")


def _config(a) -> acquisition.CompanyConfig:
    companies = acquisition.load_companies(Path(a.companies))
    cfg = companies.get(a.company.lower()) or companies.get(acquisition.slugify(a.company))
    if cfg is None:   # uploads only: no config entry needed
        cfg = acquisition.CompanyConfig(name=a.company, slug=acquisition.slugify(a.company))
    return cfg


def _need_key(a) -> None:
    if not a.offline and not os.environ.get("ANTHROPIC_API_KEY"):
        print("note: ANTHROPIC_API_KEY is not set; only cached model responses can be used", file=sys.stderr)


def run_agent(a) -> dict | None:
    if a.model:
        os.environ["DECARB_MODEL"] = a.model
    if getattr(a, "strong_model", None):
        os.environ["DECARB_STRONG_MODEL"] = a.strong_model
    data_dir = Path(getattr(a, "data_dir", "data"))
    cfg = _config(a)
    years = [a.year] if a.year else acquisition.default_years(a.years)
    out = Path(getattr(a, "out_dir", "out")) / cfg.slug
    stop = a.stage or "memo"
    no_llm = getattr(a, "no_llm", False)
    llm = ClaudeLLM(cache_dir=Path(getattr(a, "cache_dir", ".cache")), usage_log=out / "usage.jsonl", offline=a.offline)

    # 1 acquire
    if getattr(a, "pdf_dir", None):
        got = acquisition.import_pdfs(Path(a.pdf_dir), cfg.slug, years, data_dir)
        print(f"imported {len(got)} PDFs: " + ", ".join(f"FY{y} <- {p.name}" for y, p in sorted(got.items())))
    manifest = acquisition.acquire(cfg, years, data_dir=data_dir, llm=None if no_llm else llm,
                                   min_years=None if len(years) > 1 else 1)
    ok = sorted(int(y) for y, e in manifest["years"].items() if e.get("status") == "ok" and int(y) in years)
    print(f"reports: {ok}; gaps: {manifest.get('gaps', [])}")
    if stop == "acquire":
        return None

    # 2 extract (reuses data/extracted if the PDF hash matches)
    ext_dir = data_dir / "extracted" / cfg.slug
    ys = []
    for fy in ok:
        p = ext_dir / f"{fy}.json"
        e = manifest["years"][str(fy)]
        if p.exists() and load_year(p).pdf_sha256 == e["sha256"]:
            y = load_year(p)
        else:
            _need_key(a)
            y = extract_year(data_dir / "reports" / cfg.slug / f"{fy}.pdf", cfg.slug, fy, e["url"], llm, out_dir=ext_dir)
        ys.append(y)
        f = y.fields

        def v(k):
            return f"{f[k].value_tco2e:,.0f}" if k in f and f[k].value_tco2e is not None else "-"
        print(f"FY{fy}: S1 {v('scope1')} | S2 loc {v('scope2_location')} | S2 mkt {v('scope2_market')} | "
              f"S3 {v('scope3_total')} t CO2e; {len(y.extraction.targets)} targets; {len(y.flags)} flags")
    if stop == "extract":
        return None

    # 3 validate + reconcile
    rec_path = data_dir / "reconciled" / f"{cfg.slug}.json"
    reconciliation.reconcile(ys, llm=None if no_llm else llm, out_path=rec_path)
    rec = reconciliation.load(rec_path)
    n_err = sum(i["severity"] == "error" for i in rec["issues"])
    print(f"reconciled: {len(rec['candidates'])} discontinuity candidates, {len(rec['structural_events'])} "
          f"structural events, {n_err} validation errors")
    if stop == "reconcile":
        return None

    # 4 evidence
    ev = evidence.build_evidence(rec)
    out.mkdir(parents=True, exist_ok=True)
    (out / "evidence.json").write_text(json.dumps(ev, indent=1, default=str))
    if stop == "evidence":
        return None

    # 5 assumptions
    apath = out / "assumptions.yaml"
    sector = approval_sector(apath) or classify(None if no_llm else llm, rec)
    items = approval.merge(adapter.propose(rec, ev, sector), apath)
    if a.budget is not None:
        for it in items:
            if it["field"] == "budget_eur":
                if it["status"] != "edited" or it["value"] != float(a.budget):
                    it.update(proposed=it.get("proposed", it["value"]), value=float(a.budget), status="edited",
                              basis="--budget on the command line; variants 0.5x and 2x")
    if a.interactive:
        items = approval.interactive(items)
    approval.save(items, apath)
    print(f"assumptions: {len(items) - len(approval.pending(items))} of {len(items)} approved ({apath})")
    if stop == "assumptions":
        return None

    # 6 decide
    box = decision.Toolbox(rec, ev, items, name=cfg.name)
    box.all_runs()
    tool_log: list = []
    flags: list[str] = []
    if no_llm:
        d = decision.python_decision(box)
    else:
        _need_key(a)
        dd, flags = decision.decide(llm, box, log=tool_log)
        d = decision.render_decision(dd, box) if dd else decision.python_decision(box)
        if dd is None:
            flags.append("decision agent gave no valid answer; optimiser pick shown")
    if stop == "decide":
        print(json.dumps(d, indent=1))
        return d

    # 7 memo
    res = memo.write(out, name=cfg.name, rec=rec, ev=ev, items=items, box=box, decision=d, flags=flags,
                     usage=usage_summary(out / "usage.jsonl"), tool_log=tool_log)
    pick = res["recommended"]
    print(f"recommendation: {pick['label'] if pick else 'none'} ({res['status']}); memo: {out / 'memo.md'}")
    print("usage:", json.dumps(usage_summary(out / "usage.jsonl")))
    return res


def approval_sector(path: Path) -> tuple[str, str] | None:
    """Reuse the sector from an existing assumptions file, so the classification runs once."""
    if not path.exists():
        return None
    for it in approval.load(path):
        if it["field"] == "sector":
            return it.get("proposed", it["value"]) if it["status"] == "edited" else it["value"], it["basis"]
    return None
