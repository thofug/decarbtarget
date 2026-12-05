# decarbtarget

`decarbtarget` derives, times and benchmarks corporate emission reduction targets. It runs in four modules:

| Module | Question | Basis |
|---|---|---|
| 0 `ladder` | What is the most ambitious target the cost limit allows, and which non-SBTi target applies if no SBTi target fits? | Modules 1, 3 and 4, EU benchmark rate, national pledges, own target; MAC merit order and MAC curve (`costs.py`) |
| 1 `methods` | Which SBTi methods apply, which targets are mandatory, what ambition do they demand? | SBTi CNZS V1.3.1 and V2.0, switchable |
| 2 `timing` | Which submission year, base year, target year and scope 3 boundary give the easiest valid target, and which is the most ambitious target the plan still meets? | Module 1 rules plus forecast and regulatory events |
| 3 `budgets` | What share of the remaining carbon budget can the company claim under different fairness principles? | IPCC AR6 (default) or IGCC 2025 budgets; eight allocation principles |
| 4 `alignment` | Which warming level matches the current planning round? | Budget-based (Module 3) and pathway-based (AR6 categories, CDP-WWF regression) |

Module 3 and 4 work without SBTi. They support targets set on carbon budgets and equity
principles, and a check of the plan against IPCC pathways.

## Quick start

```bash
pip install -e ".[dev]"
decarbtarget run examples/industrial_manufacturer.yaml       # ladder + all modules, report + CSV + figures in results/
decarbtarget target examples/cement_producer.yaml             # target ladder under the cost limit, MAC curve
decarbtarget run examples/premium_automaker.yaml              # case 1: anonymised premium automaker
decarbtarget assess examples/cement_producer.yaml --rulebook v2.0
decarbtarget budget examples/industrial_manufacturer.yaml --temperature 1.7 --source igcc_2025
decarbtarget align examples/industrial_manufacturer.yaml --scopes s123 --tail net_zero
decarbtarget init my_case.yaml                                 # interactive questionnaire
pytest
```

## Layout

- `src/decarbtarget/`: `inputs.py` (case file, events), `pathways.py` (ACA, linear residual,
  SDA, intensity), `methods.py` (Module 1), `timing.py` (Module 2), `budgets.py` (Module 3),
  `alignment.py` (Module 4), `costs.py` (MAC merit order), `ladder.py` (target ladder), `report.py`, `figures.py`, `cli.py`, `interactive.py`.
- `src/decarbtarget/data/`: rulebooks, sector catalogue, SDA pathways (indicative), IPCC AR6 and
  IGCC 2025 budgets, AR6 scenario categories, CDP-WWF regression, region data (indicative).
- `examples/`: anonymised dummy cases and case 1 (`premium_automaker.yaml`, public data, built by
  `scripts/premium_automaker/build_case.py`, write-up in `docs/cases/premium_automaker.md`).
- `docs/method.md`: formulas, sources and reasoning per module. `docs/input_spec.md`: case file format.
- `src/decarbtarget/agent/`, `src/decarbtarget/eval/`: agent layer and its evaluation (`docs/agent.md`).

## Agent

`decarbtarget agent` reads a company's last five sustainability reports and recommends a target.
The model reads and judges; Python counts: every extracted value carries a page and a verbatim
quote that Python checks, missing data becomes an assumption the user approves, and the model
never computes a number that ends up in the output. Details: `docs/agent.md`.

```mermaid
flowchart LR
  A[Report PDFs<br/>upload, URL or web search] --> B[Extract per year<br/>values as printed + page + quote]
  B --> C[Validate<br/>Python checks]
  C --> D[Reconcile<br/>model labels, Python applies rules]
  D --> E[Evidence<br/>realised rates, target delivery]
  E --> F[Assumptions<br/>assumptions.yaml, human approval]
  F --> G[Decide<br/>tool loop on the optimiser]
  G --> H[memo.md + result.json]
```

```bash
pip install -e ".[agent]"
export ANTHROPIC_API_KEY=...                     # never commit it
cp companies.example.yaml companies.local.yaml   # optional: report URLs per year
decarbtarget agent --company "Example AG" --pdf-dir ~/reports/example   # or PDFs in data/reports/<slug>/<FY>.pdf
decarbtarget agent --company "Example AG" --interactive --budget 5e8    # approve assumptions, set the cost limit
decarbtarget agent --company "Example AG" --no-llm --offline            # reuse extractions, optimiser pick only
make eval                                        # after `decarbtarget annotate --company ...` and filling eval/gold/
```

Company names, PDFs, model responses, outputs and gold files stay in git-ignored folders
(`companies.local.yaml`, `data/`, `.cache/`, `out/`, `eval/`). Evaluation results on real reports
are not in this repo yet. Limits: scope 2 location- versus market-based mismatch, generic measure
library, budget proxy from climate capex, SDA sectors run as cross-sector (see `docs/agent.md`).

## Status

First version, December 2026. Values marked VERIFY or ASSUMPTION in `data/` and `docs/method.md`
need a check before external use, in particular the V2 residual levels, the SDA pathway values,
the region data and the CDP-WWF V1.5 parameters.

## Citation

If you use or refer to this tool, its method or its results, please cite the repository:

> Fugger, T. (2026). *decarbtarget: deriving, timing and benchmarking corporate emission
> reduction targets under a cost limit* (version 0.1.0). Software and documentation.
> https://github.com/thofug/decarbtarget

GitHub shows the same reference under "Cite this repository" (from `CITATION.cff`). For the
sector-integrated portfolio method behind the related tool `sipd`, cite the dissertation:

> Fugger, T. (2026). *Sector-integrated Portfolio Decarbonisation for Automotive OEMs*.
> Dissertation, Technische Universität Braunschweig. Vulkan Verlag, Essen. ISBN 978-3-8027-8423-1.

Please also cite the primary sources of any pathway, budget or benchmark you report from this
tool (listed in `docs/method.md` and in the header of each data file), because the tool only
applies them.

## Licence

No licence. © 2026 Thomas Fugger, all rights reserved. You may read the code and documentation
here, but you may not copy, modify, distribute or use them without my written permission. Please
get in touch if you want to use the work.
