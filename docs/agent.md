# Agent layer: from published reports to a target recommendation

The agent reads a company's last five sustainability reports, turns them into the optimiser's
case file and recommends a target. It is optional (`pip install -e ".[agent]"`); the optimiser
runs without it.

## Design rule

The model reads and judges; Python counts. The model never computes a number that ends up in
the output:

- It extracts values as printed (number and unit) with a page and a verbatim quote. Python
  converts units and checks that the quote and the number occur on that page.
- It labels discontinuities in the time series. Python applies fixed rules to the numbers.
- It chooses among optimiser runs and explains the choice. Figures in the explanation are
  placeholders (`{R1.3.cost_eur}`) that Python fills in; a number the model types anyway must
  occur in the tool result it cites. The memo takes all figures from Python.
- Missing data becomes an assumption with an id, a basis and an approval status, never a guess.

Why: a recommendation on a company's climate target has to survive an audit. A number with a
page and a quote can be checked in seconds; a number the model computed cannot.

## Pipeline

| Step | Module | Model | Output |
|---|---|---|---|
| 1 Acquire | `acquisition.py` | web search only as a fallback | `data/reports/<slug>/<FY>.pdf`, `manifest.json` |
| 2 Extract | `extraction.py`, `pdf.py`, `units.py` | `DECARB_MODEL` (default `claude-sonnet-5-5`) | `data/extracted/<slug>/<FY>.json` |
| 3 Validate | `validation.py` | none | issues in the reconciled file |
| 4 Reconcile | `reconciliation.py` | `DECARB_STRONG_MODEL` (default `claude-opus-5-5`), labels only | `data/reconciled/<slug>.json` |
| 5 Evidence | `evidence.py` | none | `out/<slug>/evidence.json` |
| 6 Assumptions | `adapter.py`, `sector.py`, `approval.py` | sector classification only | `out/<slug>/assumptions.yaml` |
| 7 Decide | `decision.py` | strong model, tool loop on the optimiser | decision with checked claims |
| 8 Memo | `memo.py` | none | `out/<slug>/memo.md`, `result.json` |

### 1 Acquire

PDFs come from three places, in this order: files already in `data/reports/<slug>/` (uploads,
also copied there by `--pdf-dir`), URLs or local paths in `companies.local.yaml`, and the web
search tool restricted to the company's own domain. The manifest records source, URL, date,
SHA-256 and page count. The run stops if fewer than three of the five years are found, because
realised rates need at least that many points.

### 2 Extract

Each report goes to the model once through the Files API. Reports above 550 pages or 30 MB are
cut to the pages that mention emission keywords (scope 1, E1-6, base year, ...); Python maps the
page numbers back. The model returns a fixed schema: scope 1, scope 2 both methods, scope 3
total and categories, targets, levers, climate capex, intensity metrics, restatement notes,
prior-year comparatives and a company profile. A schema or structure failure is sent back once
with the error.

Why structured output and not the API's citation feature: the two cannot be combined in one
request, and a deterministic check of page and quote measures citation accuracy directly.

### 3 Validate

Checks without a model: S1 + S2 (+ S3) against a reported total within 1 %, scope 3 categories
against the scope 3 total, a factor of about 1000 between years (t and kt mixed up), identical
location- and market-based scope 2, and year-on-year changes above 40 %.

### 4 Reconcile

Python lists the candidates: a prior-year value in a later report that differs by more than 1 %
from what that year's own report said, jumps above 40 %, and restatement notes. The model labels
each candidate (restatement, base-year recalculation, boundary change, method change, real
change, extraction error) with the report text that supports it. Then Python applies the rules:
the latest report that prints a value wins, every earlier value stays in the history, boundary
changes and base-year recalculations become structural events. Why the latest value: companies
restate to correct, so the latest figure is the best estimate and the one an SBTi submission
would use.

### 5 Evidence

Per scope the realised compound and linear rate over the reported years; per disclosed absolute
target the reduction required by now on a straight line from the base year, the reduction
achieved and the rate needed from now on. Targets on scope 1+2 are tracked on market-based
scope 2 (ASSUMPTION), because most companies set them that way. Levers, capex and intensity
metrics are listed as series.

### 6 Assumptions and the case file

`adapter.py` builds the optimiser input. Disclosed values go in unchanged. Everything else is
an assumption in `assumptions.yaml`:

| Assumption | Default | Why |
|---|---|---|
| sector | model classification of the report's business description | the user knows the company better; the file shows the basis |
| region, income group, sales regions | from headquarters and revenue by region | inputs for budgets and national pledges |
| trend rates | realised compound rate, clipped to [-15 %, +5 %] a year | trend forecast: what happens if the company keeps its pace |
| stated residual | 10 % of the latest year in the net-zero year | stated forecast: straight line to the disclosed targets, then to SBTi's 90 % |
| value-added ratio, growth | sector ratio, 2 % a year | the GEVA budget principle needs value added, which reports do not give |
| budget | average climate capex per year times five | the decision in December 2026; variants at 0.5x and 2x show how much the pick depends on it |
| fallback price | 75 EUR/t (EU ETS level) | what the rest costs if no measure in the library fits |
| measures | `data/measure_library.csv`, scaled to the latest year | gives the MAC curve a shape; a disclosed renewable electricity share reduces the remaining potential |

Gaps in the history are filled visibly: a year with scope 1 and 2 but no scope 3 (often a base
year printed only as a comparative) takes the nearest year's scope 3, and a scope 3 category
missing in some years takes the nearest year's value. Without this, scope 3 would read as zero
in that year and fake a jump. Each fill appears as an adapter note in the memo (ASSUMPTION).

Sectors that need SDA production data (cement, steel, power, ...) run as `cross_sector` with a
note, because reports do not give production in a fixed form; the sector's measures stay.

### 7 Decide

The decision model has three tools: `run_ladder(forecast, budget_factor)` (six runs R1 to R6:
trend and stated forecast at 0.5x, 1x and 2x the budget), `get_evidence()` and
`get_assumptions()`. Every run row carries the required annual reduction rate, and every run
the realised rate, both computed in Python. The model answers with a recommended run and row,
claims with references, a credibility grade, what must change and the assumptions it depends on
most. Figures in claims are placeholders of the form `{ID.field}` (for example
`{R1.3.cost_eur}` or `{E4.linear_rate}`); Python fills them in with the formatted value, so the
model never types a figure. Python checks that the run and row exist, that every placeholder
names a real field, and that any number typed anyway occurs in the referenced tool results at
the precision and in the unit written (a bare "1.2" does not match 1,200,000 t; "1.2 million t"
does). Failing claims go back once; claims that still fail are dropped and flagged. The memo
keeps the template next to the filled-in text. Why a tool loop and not one prompt: the model sees only
optimiser output, so it cannot invent a ladder, and the log shows which runs it looked at.

### 8 Approve and write the memo

The memo starts with "DRAFT – assumptions not approved" until every assumption is approved or
edited (in the file or with `--interactive`). Edited values replace the proposals on the next
run. The memo lists the recommendation with figures from the ladder row, the six variants, the
full ladder of the recommended run, the track record, disclosed versus assumed inputs, data
quality issues, every citation and the model usage in tokens and USD.

## Reproducibility and cost

Downloaded PDFs (`data/`), model responses (`.cache/llm/`, one file per call, keyed by model,
prompt, document hash and schema) and uploaded file ids (`.cache/files.json`) are cached. A
repeat run, including the decision tool loop, replays from the cache; `--offline` forbids API
calls. Every call is logged to `out/<slug>/usage.jsonl` with tokens and cost.

## Evaluation

`decarbtarget annotate --company NAME` writes a gold template (`eval/gold/<slug>.yaml`): scope 1,
scope 2 market-based, scope 3 total with page, the main target, and the restatements. Fill it by
hand from the PDFs. `make eval` scores:

- field accuracy: numbers within 1 % of gold, years exact,
- citation accuracy: cited page equals the gold page; quote and number found on the page,
- restatement precision and recall against the gold list,
- stability: share of values identical across three extraction runs,
- baseline: the same model without document or tools, share of wrong and uncited numbers.

Results go to `eval/results.md` (git-ignored; `--anonymise` labels companies A, B, C).

## Limits

- Scope 2: the optimiser works on location-based scope 2, while renewable electricity purchases
  and most targets act on market-based scope 2. The renewable measure therefore abates
  location-based emissions, which overstates what certificates achieve.
- The stated forecast follows absolute targets only; intensity targets and category-level scope 3
  targets are listed as evidence but do not shape the forecast.
- The measure library is generic and indicative (ASSUMPTION, VERIFY per row).
- The budget default treats climate capex as a proxy for what the company can spend on top of
  the plan; it is not additional cost by definition.
- SDA sectors run as cross-sector until production data can be extracted reliably.
- Scanned PDFs without a text layer fail the citation check, because Python cannot find the
  quote; the values are still extracted but flagged.
