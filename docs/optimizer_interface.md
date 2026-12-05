# Optimiser interface

This file records the public interface of `decarbtarget` as it stands in v0.1.0, so the agent
layer can call it without touching its maths. Everything here runs without an LLM.

## Entry points

| Entry point | Call | Returns |
|---|---|---|
| CLI | `decarbtarget run CASE.yaml [--out DIR]` | report, CSVs and figures for modules 0 to 4 in `DIR` (default `results/<case>/`) |
| CLI | `decarbtarget target CASE.yaml` | module 0 only: ladder, recommendation, MAC curve |
| CLI | `decarbtarget assess / timing / budget / align CASE.yaml` | modules 1 to 4 one by one |
| CLI | `decarbtarget init [PATH]` | interactive questionnaire that writes a case file |
| Python | `inputs.load_company(path)` or `inputs.company_from_dict(d)` | `Company` (validated by `inputs.validate`) |
| Python | `ladder.build_ladder(c)` | `pandas.DataFrame`, one row per rung (columns below) |
| Python | `ladder.recommend(c, ladder)` | `dict` with the pick and two reference points |
| Python | `costs.mac_table(c, ty)` | list of dicts, one per measure, sorted by cost per net tonne |
| Python | `methods.assess(c, rid)`, `timing.optimise(c)`, `budgets.allocate_all(c)`, `alignment.temperature_alignment(c)` | modules 1 to 4 |

The agent calls the Python functions, not the CLI: they return typed tables, so no output has to
be parsed back from Markdown.

## Input: the case dictionary

`company_from_dict(d)` takes the same structure as a case YAML file (full field list in
`docs/input_spec.md`). Units: emissions in tCO2e per year, money in EUR (cost, turnover) or USD
(value added), shares as fractions.

| Block | Required fields | Optional fields that change results |
|---|---|---|
| `company` | `name`, `sector` (key in `data/sectors.yaml`), `region`, `turnover_eur`, `fte`, `submission_year`, `net_zero_year` | `country_income`, `base_year`, `target_year`, `lce_share`, `sales_regions`, `temperature_principle`, `sda_activity`, `value_added_column` |
| `emissions.history` | per actual year: `s1`, `s2` (location-based), `s3` as `{category: value}` | `flag` |
| `emissions.forecast` | per plan year to at least 2040: same keys | |
| `activity` | none | per year: `value_added_usd`, `production` (SDA sectors), benchmark intensities such as `ttw_gco2_km` |
| `events` | none | regulatory or structural changes applied to the forecast |
| `cost` | none (module 0 needs `max_additional_eur`) | `discount_rate`, `fallback_eur_per_t` |
| `measures` | none | per measure: `name`, `scope`, `categories`, `start_year`, `ramp_years`, `abatement_t`, `cost_eur_per_t` or `tiers`, `side_effects` |

Rules the optimiser enforces or assumes:

- History wins where history and forecast overlap. Base years must be actual years.
- `s2` is location-based. The optimiser has no market-based field.
- The forecast is the planning round including planned measures; `measures` lists only what
  comes on top.
- Without `cost.max_additional_eur` the ladder still builds, but every rung counts as within the
  limit.
- Without `fallback_eur_per_t`, gaps the measures cannot close make a rung infeasible.

## Output: the ladder table

`build_ladder(c)` returns one row per rung, ordered from the highest ambition down:

| Column | Unit | Meaning |
|---|---|---|
| `family` | | `SBTi`, `Alternative` or `Own` |
| `label`, `rulebook` | | rung name, rulebook or reference (`v1.3.1`, `v2.0`, `IPCC AR6 budget`, `EU BMR`, ...) |
| `base_year`, `target_year`, `net_zero_year` | year | |
| `s12_target`, `s3_target` | tCO2e | absolute target in the target year |
| `s3_cover` | | scope 3 categories the target covers |
| `gap_s12`, `gap_s3` | tCO2e | planning round minus target in the target year (negative = already beaten) |
| `cost_eur` | EUR, discounted | additional cost to close both gaps, cumulative to the common cost horizon |
| `fallback_eur`, `fallback_share` | EUR, fraction | part of the cost priced at the fallback rate |
| `implied_temp`, `temp_basis` | °C | primary temperature reading (`sector` or `budget`) |
| `temp_sector`, `temp_budget`, `temp_ar6` | °C | the three readings |
| `measures`, `note` | text | measures used with deployed share; rulebook notes |
| `within_limit` | bool | cost within `max_additional_eur` |

`ladder.attrs` holds `limit`, `horizon` (cost horizon year), `dropped` (alternatives at least as
ambitious as the SBTi minimum) and `already_met` (alternatives the company already achieves).

`recommend(c, ladder)` returns `pick` (the first row within the limit, or `None`),
`redirected` (pick is not SBTi), `sbti_reachable`, `plan_temp` (planning round alone),
`limit_temp` and `limit_abatement` (what the full limit buys), and `target_year`.
