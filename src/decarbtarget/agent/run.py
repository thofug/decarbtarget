"""``decarbtarget agent``: the pipeline driver (stages grow with the milestones)."""

from __future__ import annotations

import json
import os
from pathlib import Path

from . import acquisition
from .extraction import extract_year
from .llm import ClaudeLLM, usage_summary


def run_agent(a) -> None:
    if a.model:
        os.environ["DECARB_MODEL"] = a.model
    companies = acquisition.load_companies(Path(a.companies))
    cfg = companies.get(a.company.lower()) or companies.get(acquisition.slugify(a.company))
    if cfg is None:
        raise SystemExit(f"{a.company!r} not in {a.companies}; copy companies.example.yaml and add it")
    years = [a.year] if a.year else acquisition.default_years(a.years)
    out = Path("out") / cfg.slug
    llm = ClaudeLLM(cache_dir=Path(".cache"), usage_log=out / "usage.jsonl", offline=a.offline)
    manifest = acquisition.acquire(cfg, years, llm=llm, min_years=None if len(years) > 1 else 1)
    print(f"reports: {sorted(y for y, e in manifest['years'].items() if e.get('status') == 'ok')}; "
          f"gaps: {manifest.get('gaps', [])}")
    if a.stage == "acquire":
        return
    folder = Path("data") / "reports" / cfg.slug
    for fy in years:
        e = manifest["years"].get(str(fy), {})
        if e.get("status") != "ok":
            continue
        y = extract_year(folder / f"{fy}.pdf", cfg.slug, fy, e["url"], llm,
                         out_dir=Path("data") / "extracted" / cfg.slug)
        f = y.fields
        def v(k):
            return f"{f[k].value_tco2e:,.0f}" if k in f and f[k].value_tco2e is not None else "-"
        print(f"FY{fy}: S1 {v('scope1')} | S2 loc {v('scope2_location')} | S2 mkt {v('scope2_market')} | "
              f"S3 {v('scope3_total')} t CO2e; {len(y.extraction.targets)} targets; {len(y.flags)} flags")
        for fl in y.flags:
            print(f"  flag: {fl}")
    print("usage:", json.dumps(usage_summary(out / "usage.jsonl")))

