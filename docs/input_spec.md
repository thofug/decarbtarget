# Input specification

One YAML file per case. `decarbtarget init` writes one interactively; `examples/` holds two
complete dummy cases. Emissions in tCO2e, money in EUR (size thresholds) or USD (value added).

```yaml
company:
  name: Industrial manufacturer (anonymised)   # label only; keep cases anonymised
  sector: cross_sector          # key from src/decarbtarget/data/sectors.yaml
  country_income: high          # high | other (World Bank income group, for V2 Category A)
  region: Germany               # row in data/regions.csv (Module 3)
  turnover_eur: 8.0e+09         # V2 company category
  fte: 30000
  balance_sheet_eur: 6.0e+09    # optional
  submission_year: 2027         # planned submission
  submission_years: [2027, 2028, 2029]   # Module 2 search space (optional)
  net_zero_year: 2050
  base_year: 2019               # optional, fixes the V1.3.1 base year in Module 1
  target_year: 2032             # optional
  first_cycle: true             # first V2 validation: shorter cycle allowed
  lce_share: 0.45               # low-carbon electricity share, most recent year (V2 scope 2)
  electricity_growth: 0.02      # average annual growth over the cycle (V2 C12.4)
  fossil_fuel_revenue_share: 0.0
  sda_activity: production      # activity column for sector intensity (SDA sectors)
  value_added_column: value_added_usd

emissions:
  history:                      # actual years; base years must come from here
    2019: {s1: 225000, s2: 140000, s3: {1: 2600000, 11: 4900000}, flag: 0}
  forecast:                     # planning round, without the events below
    2026: {s1: 180000, s2: 68000, s3: {1: 2200000, 11: 4100000}}

activity:                       # optional; per year
  2019: {value_added_usd: 3.8e+09, production: 1.1e+06}

events:                         # optional; applied to forecast years
  - name: Product regulation
    year: 2030
    kind: ramp                  # step | ramp
    ramp_years: 3
    change: -0.30               # relative change once fully effective
    scope: s3                   # s1 | s2 | s3
    categories: [11]            # scope 3 categories (omit = all)
    structural: false           # true for M&A: base year recalculation check
    in_forecast: false          # true if the forecast already contains the effect

cost:                           # optional; enables the target ladder recommendation
  max_additional_eur: 6.0e+07   # cumulative to the latest target year on the ladder, on top of the planning round
  discount_rate: 0.05           # discount to the submission year
  fallback_eur_per_t: 250       # price for gaps no listed measure closes; omit = not closable

measures:                       # additional measures beyond the planning round (MAC entries)
  - name: Process heat electrification
    scope: s1                   # s1 | s2 | s3
    categories: [1]             # scope 3 only; omit = all categories
    start_year: 2028
    ramp_years: 3               # linear ramp to full abatement
    abatement_t: 40000          # tCO2e per year at full effect
    cost_eur_per_t: 90          # levelised cost per tonne
    side_effects: {1: 0.14}     # optional: t added (+) or removed (-) per t abated, by column
                                # (scope 3 category number or s1/s2); e.g. a BEV ramp adds battery
                                # emissions in category 1
  - name: Low-carbon steel      # cost tiers instead of cost_eur_per_t: rising marginal cost
    scope: s3
    categories: [1]
    start_year: 2028
    abatement_t: 900000
    tiers:                      # shares of abatement_t at their own price; shares sum to 1
      - {share: 0.5, cost_eur_per_t: 80}
      - {share: 0.5, cost_eur_per_t: 140}
```

A measure with `tiers` becomes one merit-order entry per tier ("name (tier k)"), so the cheap
part of a lever enters early and the expensive part late.

Optional under `company`: `sales_regions: {EU27: 0.41, USA: 0.17, China: 0.25, World: 0.17}`
(sales shares for the national-pledges rung; keys from `data/ndc_pathways.csv`, others count as
World; default: the company's `region`).

Optional under `company`: `temperature_principle: grandfathering` (allocation principle for the
budget temperature reading of each rung; any principle from Module 3).

Optional under `activity` per year: an intensity column that matches a sector benchmark in
`data/sector_benchmarks.csv`, e.g. `ttw_gco2_km` (new-vehicle tank-to-wheel gCO2/km, WLTP) for
automakers. If present, the ladder ranks rungs by the sector reading; otherwise by the budget
reading.

Rules:

- `s2` is location-based (V2 C9.4 uses the location-based inventory for ambition).
- `flag` is the FLAG part of scope 1 and 3, used for the 20 % trigger only.
- History wins where history and forecast overlap.
- The forecast contains the planned measures. List under `measures` only what comes on top.
- Use rounded values (two significant figures) and mark non-public inputs as ASSUMPTION in comments.
