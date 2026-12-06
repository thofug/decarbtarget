# Project context for Claude Code

## What this is
`decarbtarget` (repo thofug/decarbtarget, public): a standalone Python tool to derive, time and benchmark
corporate emission reduction targets. Owner: Thomas Fugger. Separate from `sipd` (no code
dependency; a sipd adapter for forecasts is a possible later addition).
No licence (all rights reserved): do not add a licence file or licence headers.

## Hard rules (same as sipd)
- No dissertation data. Citing methods and equations is fine.
- Cases are anonymised: no company names in code, docs or file names; round inputs to two
  significant figures.
- Only public sources for factors, pathways and budgets; cite them in the data file header.
  Every non-public or self-derived input is marked `ASSUMPTION`; values taken from a source but
  not re-read from the primary text are marked `VERIFY`.
- Docs: plain English, verb-driven sentences, no em dashes, no filler phrases.
- Explain in the docs why each method is chosen, not only what it does.

## Modules
0. `ladder.py` + `costs.py`: entry point. Assumptions incl. additional measures and a cost limit;
   SBTi rungs from highest ambition down, then non-SBTi fallbacks (AR6 C1-C5, budget pathways,
   EU CTB 7 % rate, sales-weighted national pledges), then the own target (plan + full limit);
   recommend the first rung within the limit. Three temperature readings per rung: sector
   benchmark (primary where available, TPI autos), budget (primary otherwise), AR6 (comparison).
   Measures may carry `side_effects` and cost `tiers`. Every run draws the MAC curve (`fig_mac.png`).
1. `methods.py`: SBTi method selection. Rulebooks `v1.3.1` (CNZS V1.3.1 + NTC V5.3.1 + Method
   Appendix ACA, Eq. 1-10) and `v2.0` (CNZS V2.0, June 2026), switchable. FINZ held open
   (`finz_placeholder`).
2. `timing.py`: search over submission year, rulebook, base year, target year and scope 3
   boundary; objectives gap in target year, cumulative overshoot, most ambitious target met;
   regulatory/structural events; validation-risk flags. Think like a shrewd company, stay
   inside SBTi rules.
3. `budgets.py`: budgets beyond SBTi. Default IPCC AR6 (moved to 2026), switch IGCC 2025.
   Eight effort-sharing principles.
4. `alignment.py`: temperature of the planning round. Budget-based (main) plus AR6 categories
   and CDP-WWF regression; AR6 and IGCC side by side.
5. `agent/` (optional extra `[agent]`): reports -> extraction with page citations -> validation ->
   reconciliation (model labels, Python rules) -> evidence -> assumptions.yaml (human approval) ->
   decision tool loop on the ladder (runs R1-R6: trend/stated x budget 0.5/1/2) -> memo. Rule: the
   model never computes an output number; claims are number-checked against tool results. `eval/`:
   gold templates, metrics, LLM-only baseline, `make eval`. Method and limits: `docs/agent.md`.
   Company names only in git-ignored files (`companies.local.yaml`, `data/`, `.cache/`, `out/`, `eval/`).

## Figures
Use the dissertation palette from sipd (`figures.py` header lists the roles): navy = actual/plan
and SBTi, crimson = non-SBTi alternatives, yellow = own target and use phase, blue-grey =
upstream. Keep these roles in every new figure.

## Cases
- Case 1 anonymised premium automaker: `scripts/premium_automaker/build_case.py` (sources listed
  without names), `examples/premium_automaker.yaml` (generated), `sensitivity.py`,
  write-up `docs/cases/premium_automaker.md`. Never name the company in the repo.

## Commands
```bash
pip install -e ".[dev]"
decarbtarget run examples/industrial_manufacturer.yaml
pytest
```

## Open points
- V2 residual levels per scope and any minimum rates (pathway resources due Q4 2026).
- SDA pathway values are placeholders; add official sector tool values where licence allows.
- CDP-WWF V1.5 regression parameters; AR6 C4-C7 rows marked recalled.
- Region data indicative; replace with GCB / UN WPP / IMF series.
- Ladder (decisions Dec 2026, docs/method.md "Known weaknesses and options"): cost tiers done,
  robust LP held in reserve; side effects stay within the scope group; missing fallback price
  only warns; V2 in SDA sectors waits for SBTi V2 sector pathways. Sector benchmarks only for
  automotive so far; add more sectors to `data/sector_benchmarks.csv`.
- Module 2 for SDA intensity targets; FINZ module; sipd adapter.
- Agent: not yet run on real reports (needs ANTHROPIC_API_KEY and PDFs); eval results pending.
  Open: internal carbon price as an extracted field, intensity and category targets in the stated
  forecast, SDA production data, Batch API for eval extractions.
