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
| M5 | Low-carbon steel beyond current contracts | S3 cat 1 | 2028, 4 y | 0.9 Mt | 110 | up to -70 % per t steel; premium 100 to 250 EUR per t steel |
| M6 | Logistics: rail, e-trucks, HVO | S3 cat 4 | 2027, 4 y | 0.6 Mt | 120 | HVO and e-truck premiums |
| M7 | Plants: heat electrification and geothermal | S1 | 2028, 4 y | 0.19 Mt | 130 | company pilots (geothermal, wood chips) |
| M8 | BEV share 10 pp above plan (pricing, incentives) | S3 cat 11 | 2028, 3 y | 5.8 Mt | 174 | margin gap of about 4,000 EUR per BEV over about 26 t saved; side effect +0.14 t cat 1 per t |
| M9 | ICE efficiency: 48 V and full hybrids | S3 cat 11 | 2028, 3 y | 2.0 Mt | 250 | technology cost per g/km over 200,000 km |

Fallback price for gaps no measure closes: 475 EUR/t, the EU fleet excess emissions premium
(95 EUR per g/km) spread over 200,000 km. The company uses the same figure as its internal
carbon price, so it is the price at which the company itself says it is indifferent.
Cost limit: 1.5 bn EUR cumulative to the target year, discounted at 7 % (ASSUMPTION, about a
quarter of one year's automotive EBIT).

## Results

![Target ladder](premium_automaker/fig_ladder.png)

The ladder steps down twice before it finds a rung within the limit:

1. V2, net zero 2040: about 5.4 bn EUR. Out.
2. V1.3.1, 1.5 °C on all scopes, net zero 2040: about 11 bn EUR. Out. The V1 scope 3 boundary
   the tool picks (categories 6, 7, 11: the smallest set above 67 %) leaves out the supply
   chain, so only the expensive use-phase measures can close the gap.
3. V1.3.1, 1.5 °C, net zero 2050: about 1.7 bn EUR. Just out.
4. **V2 minimum, net zero 2050: about 0.15 bn EUR. Recommended** (implied 1.64 °C).
5. V1.3.1 minimum (scope 3 well-below 2 °C): about 2 m EUR. This is the type of target the
   company holds today.

![MAC curve](premium_automaker/fig_mac.png)

The MAC curve shows why. The supply chain measures (M2 to M4) deliver about 5 Mt for less than
50 EUR/t and close the V2 minimum gap on their own. Every step beyond that needs the use phase:
M8 (faster BEV ramp) is the single largest lever at about 170 EUR per net tonne, well below
the 475 EUR/t internal price. The 1.5 bn EUR limit buys about 9.6 Mt in 2030 (yellow line);
the 1.5 °C, net zero 2040 rungs need 15 to 17 Mt.

**Sensitivity: cost limit and BEV ramp.** Recommended rung per cell (`sensitivity.py`):

| Cost limit | BEV delayed (28 % in 2030) | Planning round (38 % in 2030) | Stated ambition (50 % in 2030) |
|---|---|---|---|
| 0 bn EUR | IPCC AR6 C2 pathway (1.5 C after high overshoot), 1.70 °C (non-SBTi) | Carbon budget 2.0 °C, geva, 1.67 °C (non-SBTi) | Carbon budget 1.7 °C, grandfathering, 1.66 °C (non-SBTi) |
| 0.05 bn EUR | Carbon budget 2.0 °C, grandfathering, 1.69 °C (non-SBTi) | minimum (S3 WB2C), 1.65 °C | 1.5 °C, net zero 2050, 1.61 °C |
| 0.2 bn EUR | Carbon budget 2.0 °C, grandfathering, 1.69 °C (non-SBTi) | V2 minimum, net zero 2050, 1.64 °C | 1.5 °C, net zero 2050, 1.61 °C |
| 0.5 bn EUR | Carbon budget 2.0 °C, geva, 1.67 °C (non-SBTi) | V2 minimum, net zero 2050, 1.64 °C | 1.5 °C, net zero 2050, 1.61 °C |
| 1 bn EUR | Carbon budget 2.0 °C, geva, 1.67 °C (non-SBTi) | V2 minimum, net zero 2050, 1.64 °C | 1.5 °C, net zero 2050, 1.61 °C |
| 1.5 bn EUR | Carbon budget 2.0 °C, geva, 1.67 °C (non-SBTi) | V2 minimum, net zero 2050, 1.64 °C | 1.5 °C, net zero 2050, 1.61 °C |
| 2 bn EUR | V2 minimum, net zero 2050, 1.64 °C | 1.5 °C, net zero 2050, 1.61 °C | V2, net zero 2040, 1.60 °C |
| 6 bn EUR | V2 minimum, net zero 2050, 1.64 °C | V2, net zero 2040, 1.60 °C | V2, net zero 2040, 1.60 °C |
| 12 bn EUR | V2, net zero 2040, 1.60 °C | V2, net zero 2040, 1.60 °C | V2, net zero 2040, 1.60 °C |
| (no measures) | plan alone 1.69 °C | plan alone 1.66 °C | plan alone 1.64 °C |


Three readings:

- With the planning round as rebuilt, any limit above about 2 m EUR keeps the company inside
  SBTi. The question is how far above the minimum it goes: about 2 bn EUR buys the 1.5 °C rung.
- If the BEV ramp stalls at 28 % in 2030, no SBTi rung fits up to 1.5 bn EUR. The ladder then
  redirects to a carbon budget pathway at 2.0 °C (GEVA or grandfathering), at 1.67 to 1.69 °C
  implied. That is the case the cascade exists for.
- At the stated 50 % BEV ambition the 1.5 °C rung costs almost nothing extra. The BEV ramp is
  worth more than every supply chain measure together, so the most valuable decision in the
  planning round is the BEV volume, not the choice of target framework.

**Temperature of the planning round.** On scope 1+2 the methods spread from 1.4 to 2.4 °C
(median 1.8 °C); the AR6 benchmark puts the all-scope plan at about 1.66 °C in 2030. GEVA
penalises the company because its value added grows slower than the global economy.

## Limits of this case

- The 2020 to 2023 split by category is partly estimated; base year 2019 and 2024 to 2025 are
  reported.
- Measure costs are order-of-magnitude anchors, not company data. M8 depends most on the
  assumed BEV margin gap; at 2,000 EUR per vehicle it falls to about 90 EUR/t.
- Scope 2 is market-based, which understates V2 S1+2 ambition.
- The implied temperature compresses near 1.6 °C; read differences below 0.05 °C as ties.
