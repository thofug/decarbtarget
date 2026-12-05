# Case 1: premium automaker

An anonymised European premium car maker with about 2.5 million deliveries a year, scope 1+2 of
about 0.8 Mt and scope 3 of about 130 Mt (2025). Use phase (category 11) makes up about two
thirds, purchased goods (category 1) about a quarter. All inputs come from the company's public
reports and investor material, rounded to two significant figures; everything else is marked
ASSUMPTION in `scripts/premium_automaker/build_case.py`. The case shows the full flow: planning
round, additional measures with cost, cost limit, target ladder and MAC curve.

```bash
python scripts/premium_automaker/build_case.py      # writes examples/premium_automaker.yaml
decarbtarget run examples/premium_automaker.yaml    # report, CSVs, figures in results/
python scripts/premium_automaker/sensitivity.py     # ladder pick across cost limits and BEV scenarios
```

## Inputs

**History 2019 to 2025.** Base year 2019 and the years 2024 and 2025 come from the restated
inventory in the 2025 sustainability statement. The years 2020 to 2022 follow the trend of the
older inventory method, scaled to the restated level; 2023 is interpolated (ASSUMPTION).
Scope 2 is market-based, because the company sets its targets on that basis. The tool's default
is location-based (SBTi V2 C9.4), so the V2 rungs are slightly too lenient here.

**Planning round 2026 to 2040.** We rebuild it from drivers rather than copying a single
number, because the target ladder needs the plan by scope and category:

| Driver | Value | Basis |
|---|---|---|
| Deliveries | 2.5 million in 2025, +1 % per year | investor material (slight growth); growth ASSUMPTION |
| BEV share | 18 % (2025), 38 % (2030), 60 % (2035), 80 % (2040) | 2025 reported; ramp ASSUMPTION, see below |
| PHEV share | 8 % (2025), 10 % to 2030, then falling | ASSUMPTION |
| Use-phase mileage | 200,000 km | VDA 900-100, as in the company's accounting |
| ICE well-to-wheel | about 200 g/km in 2025, -1.5 % per year | calibrated to the reported 85 Mt use phase |
| BEV well-to-wheel | 0.18 kWh/km x sales-weighted grid, grid -2.5 % per year | ASSUMPTION |
| Supply chain per vehicle | about 12 t (ICE), BEV +45 % falling to +25 % by 2030, -3 % per year from planned measures | calibrated to the reported 32 Mt; trend ASSUMPTION |
| Scope 1+2 | -2 % per year scope 1, 100 % renewable electricity by about 2030 | ASSUMPTION, consistent with the company's 2030 target |

Why the BEV share stays below the company's stated ambition of more than 50 % in 2030: the
company's own 2030 scope 3 target (about 110 Mt) implies a slower ramp, and the regional mix in
2026 (BEV about 5 % in the USA and 8 % in China) makes 50 % a stretch. The planning round lands
at about 100 Mt in 2030, slightly below that target. Reaching the stated ambition is a measure
(M8 below), so its cost becomes visible.

**Events.** The EU PHEV utility factor update (Euro 6e-bis) raises reported PHEV use-phase
emissions from 2027 (+2.5 % on category 11, step). The EU 2035 fleet target is already in the
BEV ramp and is only reported (`in_forecast: true`).

**Additional measures beyond the planning round** (all ASSUMPTION, anchored on public figures
where available):

| # | Measure | Scope | Start, ramp | Net abatement 2030 | EUR per net t | Anchor |
|---|---|---|---|---|---|---|
| M1 | On-site PV and PPAs, remaining sites | S2 | 2027, 2 y | 0.05 Mt | 10 | PPA premium |
| M2 | Supplier renewable electricity, n-tier extension | S3 cat 1 | 2027, 3 y | 2.0 Mt | 15 | company: about half of the supply chain target needs green power |
| M3 | Battery cells: renewable power and recycled content | S3 cat 1 | 2027, 3 y | 1.8 Mt | 35 | next-generation cells about -28 % CO2e per Wh |
| M4 | Secondary and low-carbon aluminium | S3 cat 1 | 2027, 4 y | 1.5 Mt | 40 | up to -80 % CO2e per t aluminium |
| M5 | Low-carbon steel beyond current contracts, two tiers | S3 cat 1 | 2028, 4 y | 0.45 + 0.45 Mt | 80, then 140 | up to -70 % per t steel; premium 100 to 250 EUR per t steel |
| M6 | Logistics: rail, e-trucks, HVO | S3 cat 4 | 2027, 4 y | 0.6 Mt | 120 | HVO and e-truck premiums |
| M7 | Plants: heat electrification and geothermal | S1 | 2028, 4 y | 0.19 Mt | 130 | company pilots (geothermal, wood chips) |
| M8 | BEV share 10 pp above plan (pricing, incentives), two tiers | S3 cat 11 | 2028, 3 y | 2.9 + 2.9 Mt | 128, then 221 | margin gap of about 4,000 EUR per BEV over about 26 t saved; side effect +0.14 t cat 1 per t |
| M9 | ICE efficiency: 48 V and full hybrids, two tiers | S3 cat 11 | 2028, 3 y | 1.0 + 1.0 Mt | 180, then 320 | technology cost per g/km over 200,000 km |

**Why tiers.** A single price per measure treats the first and the last tonne of a lever as
equally cheap. That flatters large levers: the first BEV units above plan go to customers who
almost buy anyway, the last ones need deep discounts. M5, M8 and M9 therefore come in two
halves, a cheap first tier and an expensive second tier. The merit order then picks the cheap
half of the BEV lever early and the expensive half late, which is closer to how a product
planner would phase it. A full optimisation (LP over measure shares, lock-in and ramp limits)
would capture this better still; it is held in reserve (see `docs/method.md`, weakness 2).

Fallback price for gaps no measure closes: 475 EUR/t, the EU fleet excess emissions premium
(95 EUR per g/km) spread over 200,000 km. The company uses the same figure as its internal
carbon price, so it is the price at which the company itself says it is indifferent.
Cost limit: 1.5 bn EUR cumulative to the target year, discounted at 7 % (ASSUMPTION, about a
quarter of one year's automotive EBIT).

## Results

![Target ladder](premium_automaker/fig_ladder.png)

The ladder steps down twice before it finds a rung within the limit:

1. SBTi V1.3.1, 1.5 °C on all scopes, net zero 2040: about 11 bn EUR. Out. The V1 scope 3
   boundary the tool picks (categories 6, 7, 11: the smallest set above 67 %) leaves out the
   supply chain, so only the expensive use-phase measures can close the gap.
2. SBTi V2.0, net zero 2040: about 5.4 bn EUR. Out.
3. **SBTi V1.3.1, 1.5 °C on all scopes, net zero 2050: about 1.3 bn EUR. Recommended**
   (implied 1.65 °C on the sector reading).
4. SBTi V2.0 minimum (net zero 2050): about 0.15 bn EUR.
5. SBTi V1.3.1 minimum (scope 3 well-below 2 °C): about 2 m EUR. This is the type of target the
   company holds today.

Compared with the single-price version, the tiers make the cheap half of the BEV lever
available at about 130 EUR/t, which pulls the 1.5 °C, net zero 2050 rung inside the limit.

**Three temperature readings.** Every rung carries three numbers (columns in `target_ladder.csv`):

| Reading | What it measures | Planning round | Recommended rung | Spread across rungs |
|---|---|---|---|---|
| Sector (primary) | new-vehicle tank-to-wheel gCO2/km in the target year against TPI-type benchmarks (national pledges 2.4 °C, below 2 °C 1.7 °C, 1.5 °C) | 1.73 °C | 1.65 °C | 1.60 to 2.60 °C |
| Budget | rung path 2026 to 2100 against the company's AR6 budget share (grandfathering) | | 1.69 °C | 1.56 to 3.76 °C |
| AR6 | reduction vs 2019 in the target year against AR6 category medians | | 1.61 °C | 1.60 to 2.20 °C |

The sector reading ranks the rungs because it answers the question investors ask of an
automaker: how clean are the cars it sells compared with a sector pathway. It uses the plan's
2030 fleet value of about 87 g/km and scales it by the scope 3 cut each rung demands. The
budget reading spreads widest, because it counts every tonne to 2100. It also shows a caveat:
the "carbon budget 1.7 °C" rung reads 1.85 °C on the budget scale, because after the target
year it continues at its own slope and never reaches net zero, while the budget assumes it
does. The AR6 reading compresses all SBTi rungs into 1.60 to 1.65 °C, so it serves as a cross
check only.

![MAC curve](premium_automaker/fig_mac.png)

The MAC curve shows why the 1.5 °C rungs are expensive. The supply chain measures (M2 to M4)
deliver about 5 Mt for less than 50 EUR/t and close the V2 minimum gap on their own. Every step
beyond that needs the use phase: the first BEV tier (M8) is the single largest lever at about
130 EUR per net tonne, the second tier at about 220 EUR, both well below the 475 EUR/t internal
price. The 1.5 bn EUR limit buys about 10.3 Mt in 2030 (yellow line); the net zero 2040 rungs
need 15 to 17 Mt.

**Sensitivity: cost limit and BEV ramp.** Recommended rung per cell (`sensitivity.py`; implied
temperature on the sector reading):

| Cost limit | BEV delayed (28 % in 2030) | Planning round (38 % in 2030) | Stated ambition (50 % in 2030) |
|---|---|---|---|
| 0 bn EUR | AR6 C2 pathway, 2.21 °C (non-SBTi) | Carbon budget 2.0 °C, GEVA, 1.79 °C (non-SBTi) | Carbon budget 2.0 °C, grandfathering, 1.65 °C (non-SBTi) |
| 0.05 bn EUR | Carbon budget 2.0 °C, grandfathering, 2.10 °C (non-SBTi) | V1.3.1 minimum, 1.69 °C | V2.0 minimum (NZ 2050), 1.61 °C |
| 0.2 bn EUR | Carbon budget 2.0 °C, grandfathering, 2.10 °C (non-SBTi) | V1.3.1 minimum, 1.69 °C | V2.0 minimum (NZ 2050), 1.61 °C |
| 0.5 bn EUR | Carbon budget 2.0 °C, GEVA, 2.00 °C (non-SBTi) | V1.3.1 minimum, 1.69 °C | V2.0 minimum (NZ 2050), 1.61 °C |
| 1 bn EUR | Carbon budget 2.0 °C, GEVA, 2.00 °C (non-SBTi) | V1.3.1 minimum, 1.69 °C | V2.0 minimum (NZ 2050), 1.61 °C |
| 1.5 bn EUR | V2.0 minimum (NZ 2050), 1.83 °C | V1.3.1 NZ 2050, 1.65 °C | V2.0 NZ 2040, 1.54 °C |
| 2 bn EUR | V2.0 minimum (NZ 2050), 1.83 °C | V1.3.1 NZ 2050, 1.65 °C | V2.0 NZ 2040, 1.54 °C |
| 6 bn EUR | V2.0 minimum (NZ 2050), 1.83 °C | V2.0 NZ 2040, 1.61 °C | V2.0 NZ 2040, 1.54 °C |
| 12 bn EUR | V2.0 NZ 2040, 1.64 °C | V1.3.1 NZ 2040, 1.60 °C | V2.0 NZ 2040, 1.54 °C |
| (no measures) | plan alone 2.11 °C | plan alone 1.73 °C | plan alone 1.59 °C |

Four readings:

- With the planning round as rebuilt, any limit above about 2 m EUR keeps the company inside
  SBTi. The step from the V1.3.1 minimum to the 1.5 °C rung costs about 1.3 bn EUR.
- If the BEV ramp stalls at 28 % in 2030, no SBTi rung fits up to 1 bn EUR. The ladder then
  redirects to a carbon budget pathway at 2.0 °C. On the sector reading that company sits at
  2.0 to 2.1 °C: the fleet intensity, not the framework, sets the temperature.
- At the stated 50 % BEV ambition the V2 net zero 2040 rung fits inside 1.5 bn EUR. The BEV
  ramp is worth more than every supply chain measure together, so the most valuable decision
  in the planning round is the BEV volume, not the choice of target framework.
- The sector reading now separates the scenarios clearly (plan alone 1.59, 1.73, 2.11 °C);
  the AR6 reading put all three within 0.05 °C.

**Temperature of the planning round (module 4, scope 1+2).** The methods spread from 1.4 to
2.4 °C (median 1.8 °C). GEVA penalises the company because its value added grows slower than
the global economy.

## Limits of this case

- The 2020 to 2023 split by category is partly estimated; base year 2019 and 2024 to 2025 are
  reported.
- Measure costs are order-of-magnitude anchors, not company data. M8 depends most on the
  assumed BEV margin gap; at 2,000 EUR per vehicle it falls to about 90 EUR/t.
- Scope 2 is market-based, which understates V2 S1+2 ambition.
- The sector reading uses tank-to-wheel gCO2/km from the plan (ASSUMPTION, built from the
  drivers), not a reported fleet value. The TPI temperature labels (1.5, 1.7, 2.4 °C) are a
  mapping by this tool (VERIFY).
- The AR6 reading compresses near 1.6 °C; read differences below 0.05 °C on it as ties.
