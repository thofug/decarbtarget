# Agent layer: input mapping and repo plan

## 1. Mapping: extracted report fields to optimiser inputs

| Optimiser input | Source in the agent | Adapter | Status |
|---|---|---|---|
| `emissions.history` `s1` | `scope1` per year, reconciled | direct, tCO2e | disclosed |
| `emissions.history` `s2` (location-based) | `scope2_location` | direct; if only market-based is disclosed, use it and flag `ASSUMPTION: s2 market-based` | disclosed or assumed |
| scope 2 market-based | `scope2_market` | not an optimiser input; kept for evidence (renewable lever, track record against market-based targets) | disclosed |
| `emissions.history` `s3` by category | `scope3_by_category` | direct; categories missing in a year are carried from neighbouring years and flagged | disclosed, partly assumed |
| `emissions.forecast` (to 2040) | none in reports | **adapter A** (section 2) | assumed |
| `company.sector` | report text: industry | LLM classifies to a key of `data/sectors.yaml`, cited; human approves | judged |
| `company.turnover_eur`, `fte`, `region`, `sales_regions` | not in the spec's data model | **add a `company_profile` block** to the per-year model (revenue, employees, headquarters country, revenue by region) | disclosed |
| `company.submission_year`, `net_zero_year` | `targets` (net-zero target year) | latest disclosed net-zero year; submission year = current year + 1 unless set | disclosed or assumed |
| `activity.value_added_usd` | not disclosed as such | revenue minus cost of materials if both disclosed, else revenue x sector value-added ratio, flagged | assumed |
| `activity` sector intensity (e.g. `ttw_gco2_km`, `production`) | `intensity_metrics` | direct where the metric matches a benchmark or SDA activity | disclosed |
| `events` | `notes_on_restatements`, reconciliation labels `boundary_change`, `base_year_recalculation` | structural events (`structural: true`) for the timing module | disclosed |
| `cost.max_additional_eur` | user input | **adapter C** (section 2) | user |
| `cost.fallback_eur_per_t` | internal carbon price if disclosed (`levers` or text) | else EU ETS price, flagged | disclosed or assumed |
| `measures` | `levers` and `climate_capex` | **adapter B** (section 2) | mostly assumed |

The track record from step 5 (realised rates, delivery against past targets, lever execution)
is not an optimiser input. The decision agent uses it to judge the ladder's output.

## 2. Gaps that need an adapter (decisions for you)

**A. Planning round.** Reports give history and targets, not a forecast by scope and category.
Proposal: build two forecasts in Python and run the optimiser on both.
- *Trend*: extend each scope at its realised five-year rate (step 5), capped so it never rises
  faster than the realised rate. This is the credibility case: what happens if the company keeps
  its pace.
- *Stated plan*: a straight line from the latest year to the company's own disclosed targets.
  This is the company's claim.
The gap between the two is itself evidence. Both are marked ASSUMPTION.

**B. Measures and costs (MACC).** Reports name levers and capex, but rarely abatement and cost
per tonne. Proposal: a public sector measure library in `data/measure_library.csv` (abatement as
a share of the scope or category it acts on, cost per tonne from public sources such as IEA,
MACC literature, sector roadmaps), scaled to the company's emissions; disclosed lever KPIs
(e.g. renewable share already reached) reduce the remaining potential. Every row is
ASSUMPTION with a source. Gaps beyond the library go to the fallback price. Alternative: no
measures, fallback price only (simpler, but the MAC curve is then a single step).

**C. Cost limit.** The spec leaves it open. Proposal: a required `--budget EUR` option; the agent
adds variants at 0.5x and 2x. Without `--budget`, the agent derives a default from disclosed
climate capex (e.g. Taxonomy-aligned capex over five years), flagged ASSUMPTION.

## 3. Conflicts with the house rules

1. **Company names.** `CLAUDE.md` forbids company names in code, docs and file names, and the
   repo is public. The spec names three listed companies, writes `out/<company>/` and wants an
   evaluation table in the README. One of them is the company behind the anonymised case
   `premium_automaker`, so a named evaluation would also de-anonymise that case.
   Options: (a) keep names only in git-ignored local files (`companies.local.yaml`, `data/`,
   `out/`, `eval/`); commit code and anonymised results ("company A: automaker, B: industrial
   technology, C: chemicals"); (b) relax the rule for the agent layer, because it analyses
   published reports of listed companies; (c) a private eval repo. Recommendation: (a).
2. **Report PDFs and model responses.** They are third-party documents. Proposal: cache them
   under git-ignored `data/` and `.cache/`; commit only small synthetic fixtures for tests.
   `make eval` then reproduces from the local cache, not from a fresh clone.
3. **Rounding to two significant figures.** Applies to anonymised cases. Proposal: the agent
   keeps disclosed values exactly (they carry citations); rounding applies only to anything
   committed under option (a).

## 4. Claude API design

- **Extraction with citations.** The API's built-in citations cannot be combined with
  structured outputs in one request. Proposal: structured output (Pydantic schema) where every
  value carries `page` and `quote`; Python then checks that the quote occurs on that page
  (`pypdf` text). This makes citation accuracy a deterministic check, not an LLM claim.
- **PDF handling.** Upload each report once through the Files API and reference it by
  `file_id`; prompt caching on the document for repeated passes. Reports over 600 pages or
  32 MB: locate sections first (table of contents, keyword search in Python), then send only
  those pages.
- **Batch API** for the 15 evaluation extractions (half price, not latency-sensitive).
- **Models.** `DECARB_MODEL` (default `claude-sonnet-5-5`) for extraction; `claude-opus-5-5`
  for reconciliation and decision, switchable. Refusal fallback (`fallbacks: "default"`) on.
- **Decision agent.** Messages API with a manual tool loop, because step 7 needs a human stop
  and every tool call is logged. Tools: `run_ladder(scenario, budget)`, `get_evidence()`,
  `get_assumptions()`. The tools return numbers; the model only chooses and explains.
- **Usage log.** Tokens and cost per call in `out/<company>/usage.jsonl`, summed in the memo.

## 5. Repo structure

```
src/decarbtarget/              optimiser, unchanged
src/decarbtarget/agent/        new; optional extra: pip install -e ".[agent]"
  models.py                    Pydantic data model (section 4 of the spec + company_profile)
  acquisition.py               companies.yaml, download, web search fallback, manifest.json
  extraction.py                per-year extraction, retry on validation error
  pdf.py                       page text, section locator, quote check
  validation.py                deterministic checks (scope sums, units, s2 split, +-40 %)
  reconciliation.py            LLM labels discontinuities; Python applies the rules
  evidence.py                  realised rates, delivery against past targets, levers, capex
  adapter.py                   reconciled data + adapters A to C -> case dict
  decision.py                  tool loop calling the optimiser
  approval.py                  assumptions.yaml, interactive approve / edit / reject
  memo.py                      memo.md and result.json
  llm.py                       client, caching, usage log, model selection
  cache.py                     on-disk cache for PDFs and responses
src/decarbtarget/eval/         gold templates, metrics, LLM-only baseline, eval/results.md
data/measure_library.csv       adapter B (public sources, ASSUMPTION)
tests/agent/                   unit tests on recorded fixtures, no API calls
Makefile                       make eval
```

CLI: `decarbtarget agent --company NAME [--years 5] [--budget EUR] [--interactive] [--model ...]`
and `decarbtarget annotate --company NAME` for the gold templates.

## 6. Decisions (approved December 2026)

1. Company names: (a). Names live only in git-ignored local files; committed results are
   anonymised.
2. Adapter A: both forecasts, trend and stated plan.
3. Adapter B: public measure library, scaled to the company, fallback price for the rest.
4. Adapter C: default from disclosed climate capex (ASSUMPTION); `--budget` overrides it, and
   the agent adds 0.5x and 2x variants.
5. Citations: structured output with page and quote, checked in Python.
6. Units: the model extracts each value as reported (number and unit); Python converts to
   tCO2e, so no model-made arithmetic enters a value.
