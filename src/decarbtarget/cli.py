"""Command line interface.

decarbtarget target  case.yaml                           target ladder: highest ambition within the cost limit
decarbtarget assess  case.yaml [--rulebook v1.3.1|v2.0|both]
decarbtarget timing  case.yaml
decarbtarget budget  case.yaml [--temperature 1.5] [--likelihood 0.5] [--source ipcc_ar6|igcc_2025] [--scopes s12|s123]
decarbtarget align   case.yaml [--scopes s12|s123] [--tail trend|constant|net_zero]
decarbtarget run     case.yaml [--out results/<case>]   all modules, Markdown report, CSVs, figures
decarbtarget init    [case.yaml]                          interactive questionnaire that writes a case file
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from . import report
from .alignment import temperature_alignment
from .budgets import allocate_all
from .inputs import load_company
from .ladder import build_ladder, recommend
from .methods import assess
from .timing import optimise


def _rulebooks(arg: str) -> list[str]:
    return ["v1.3.1", "v2.0"] if arg == "both" else [arg]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="decarbtarget", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("target", "assess", "timing", "budget", "align", "run"):
        p = sub.add_parser(name)
        p.add_argument("case")
        p.add_argument("--rulebook", default="both", choices=["v1.3.1", "v2.0", "both"])
        p.add_argument("--temperature", type=float, default=1.5)
        p.add_argument("--likelihood", type=float, default=0.5)
        p.add_argument("--source", default="ipcc_ar6", choices=["ipcc_ar6", "igcc_2025"])
        p.add_argument("--scopes", default="s12", choices=["s12", "s123"])
        p.add_argument("--tail", default="trend", choices=["trend", "constant", "net_zero"])
        p.add_argument("--out", default=None)
    pi = sub.add_parser("init")
    pi.add_argument("path", nargs="?", default="case.yaml")
    pa = sub.add_parser("agent", help="read published reports and recommend a target (needs the [agent] extra)")
    pa.add_argument("--company", required=True, help="name or slug in companies.local.yaml")
    pa.add_argument("--years", type=int, default=5, help="number of fiscal years (default 5)")
    pa.add_argument("--year", type=int, default=None, help="one fiscal year only")
    pa.add_argument("--stage", default=None,
                    choices=["acquire", "extract", "reconcile", "evidence", "assumptions", "decide", "memo"],
                    help="stop after this stage (default: run to the memo)")
    pa.add_argument("--pdf-dir", default=None, help="folder with uploaded report PDFs (<FY>.pdf or the year in the name)")
    pa.add_argument("--companies", default="companies.local.yaml")
    pa.add_argument("--interactive", action="store_true", help="approve, edit or reject each assumption")
    pa.add_argument("--budget", type=float, default=None, help="cost limit in EUR (default: from climate capex)")
    pa.add_argument("--model", default=None, help="extraction model (overrides DECARB_MODEL)")
    pa.add_argument("--strong-model", default=None, help="reconciliation and decision model (DECARB_STRONG_MODEL)")
    pa.add_argument("--no-llm", action="store_true",
                    help="no model after extraction: no labels, no sector call, optimiser pick only")
    pa.add_argument("--offline", action="store_true", help="use cached responses only, no API calls")
    pn = sub.add_parser("annotate", help="write a gold-annotation template for the evaluation")
    pn.add_argument("--company", required=True)
    pn.add_argument("--years", type=int, default=5)
    pn.add_argument("--companies", default="companies.local.yaml")
    pe = sub.add_parser("eval", help="score extraction against gold files; writes eval/results.md")
    pe.add_argument("--company", action="append", default=None, help="repeat; default: every eval/gold/*.yaml")
    pe.add_argument("--runs", type=int, default=3, help="extraction runs for the stability metric")
    pe.add_argument("--baseline", action="store_true", help="also score the LLM-only baseline (API calls)")
    pe.add_argument("--anonymise", action="store_true", help="label companies A, B, C in the results")
    pe.add_argument("--offline", action="store_true")
    a = ap.parse_args(argv)

    if a.cmd == "agent":
        from .agent.run import run_agent
        run_agent(a)
        return
    if a.cmd in ("annotate", "eval"):
        from .eval import cli as eval_cli
        getattr(eval_cli, a.cmd)(a)
        return

    if a.cmd == "init":
        from .interactive import questionnaire
        questionnaire(a.path)
        return
    c = load_company(a.case)
    parts = [f"# {c.name}", ""]
    if a.cmd in ("target", "run"):
        lad = build_ladder(c)
        rec = recommend(c, lad)
        parts.append(report.ladder_md(c, lad, rec))
    if a.cmd in ("assess", "run"):
        for rid in _rulebooks(a.rulebook):
            parts.append(report.assessment_md(c, assess(c, rid)))
    if a.cmd in ("timing", "run"):
        res = optimise(c)
        parts.append(report.timing_md(res))
    if a.cmd in ("budget", "run"):
        kw = dict(temperature=a.temperature, likelihood=a.likelihood, source=a.source, scopes=a.scopes)
        bud = allocate_all(c, **kw)
        parts.append(report.budgets_md(bud, a.temperature, a.likelihood, a.source, a.scopes))
    if a.cmd in ("align", "run"):
        al = temperature_alignment(c, scopes=a.scopes, tail=a.tail, likelihood=a.likelihood)
        parts.append(report.alignment_md(al))
    text = "\n".join(parts)
    print(text)

    if a.cmd == "run" or a.out:
        out = Path(a.out or Path("results") / Path(a.case).stem)
        out.mkdir(parents=True, exist_ok=True)
        (out / "report.md").write_text(text, encoding="utf-8")
        from . import figures
        if a.cmd in ("target", "run"):
            lad.to_csv(out / "target_ladder.csv", index=False)
            figures.ladder_figure(lad, out / "fig_ladder.png", rec)
            figures.mac_figure(c, lad, out / "fig_mac.png").to_csv(out / "mac.csv", index=False)
        if a.cmd in ("timing", "run"):
            res["all"].to_csv(out / "timing_candidates.csv", index=False)
            figures.timing_figure(c, res, out / "fig_timing.png")
        if a.cmd in ("budget", "run"):
            bud.to_csv(out / "budgets.csv", index=False)
            figures.budget_figure(c, list(bud["principle"]), out / "fig_budgets.png", **kw)
        if a.cmd in ("align", "run"):
            al.to_csv(out / "alignment.csv", index=False)
            figures.alignment_figure(c, out / "fig_alignment.png", a.scopes, a.tail)
        if a.cmd in ("assess", "run"):
            pd.concat([assess(c, rid).table().assign(rulebook=rid) for rid in _rulebooks(a.rulebook)]
                      ).to_csv(out / "methods.csv", index=False)
        print(f"\nWritten to {out}/")


if __name__ == "__main__":
    main()
