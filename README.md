# DecarbTargetOpt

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

## Status

First version, December 2026. Values marked VERIFY or ASSUMPTION in `data/` and `docs/method.md`
need a check before external use, in particular the V2 residual levels, the SDA pathway values,
the region data and the CDP-WWF V1.5 parameters.
