# Method

This document explains what each module computes, which source it follows and why we made
each choice. Values marked ASSUMPTION are our own; values marked VERIFY come from the
source but were not re-read from the primary text in this build.

## Step 0: target ladder under a cost limit

**Question.** What is the most ambitious target the company can afford on top of its
planning round, and where does it land if no SBTi target fits the budget?

**Flow.** The user enters the assumptions first: history, the planning-round forecast (which
already contains the planned measures and their cost), events, additional measures with
abatement and cost, and a maximum additional cost. The tool then walks down a ladder:

1. SBTi targets from the highest to the lowest ambition, for every rulebook open in the
   submission year. V1.3.1: 1.5 °C on all scopes with net zero 2040, the same with net zero
   2050, and the SBTi minimum (scope 3 at well-below 2 °C). V2.0: net zero 2040 and the
   minimum with net zero 2050. Sectors with a mandatory SDA get one V1.3.1 rung with the S1+2
   target from the sector pathway times forecast activity.
2. Alternative targets outside SBTi (next section): IPCC AR6 category pathways C1 to C5,
   carbon budget pathways (grandfathering and GEVA at 1.5, 1.7, 2.0 and 2.5 °C, IPCC AR6
   budgets), the EU Climate Transition Benchmark rate and national pledges weighted by the
   company's sales regions. The tool keeps only those less ambitious than the least ambitious
   SBTi rung, so they act as fallbacks rather than competitors. The report lists the dropped
   ones. It also removes alternatives the company has already achieved: a target at or above
   the last actual emissions of a scope group (typical for AR6 or pledge pathways measured from
   2019 when the company has cut since). Such a target allows emissions to grow from today,
   costs nothing and would win every tight budget; no investor accepts it, and SBTi rejects
   targets that are met at submission. The report lists these as "already achieved".
3. The own target: planning round plus everything the cost limit buys, cheapest measures
   first over all scopes. It always fits the limit by construction and shows what the money
   buys if no external standard binds.
4. Each rung gets a cost (below). The recommendation is the first rung, in order of
   ambition, whose cost stays within the limit; the own target comes last. If the pick is not
   an SBTi rung, the report says so and states that the target is not SBTi-validatable.

**Rung definitions.** The SBTi rungs carry the rulebook and the ambition in their label:

| Label | Rulebook | Near-term target | Net-zero year | Why it is a rung |
|---|---|---|---|---|
| SBTi V1.3.1: 1.5 °C all scopes, net zero 2040 | Corporate Net-Zero Standard V1.3.1 with the Near-Term Criteria V5.3.1, open for submissions to the end of 2027 | S1+2 and S3 on the 1.5 °C absolute contraction pathway (ACA). The dynamic ACA of the Method Appendix (Eq. 1 to 10) steepens the path when the company commits to an earlier net-zero year | 2040 | The most ambitious V1 target: 1.5 °C on every scope plus an early net-zero date |
| SBTi V1.3.1: 1.5 °C all scopes, net zero 2050 | as above | as above, with the flatter ACA that net zero 2050 implies | 2050 | 1.5 °C on every scope, latest allowed net-zero date |
| SBTi V1.3.1 minimum: S1+2 1.5 °C, S3 well-below 2 °C | as above | S1+2 at 1.5 °C (at least 4.2 % per year linear), S3 at well-below 2 °C (at least 2.5 % per year) where S3 is 40 % or more of the total; 67 % S3 coverage | 2050 | The least ambitious target SBTi validates under V1 |
| SBTi V1.3.1: 1.5 °C, sector pathway (SDA, mandatory) | as above | S1+2 from the sector intensity pathway times forecast activity | 2050 | Replaces the ACA rung in sectors where SBTi mandates the SDA |
| SBTi V2.0: net zero 2040 | Corporate Net-Zero Standard V2.0 (June 2026), for new submissions from 2027/28 | base year = most recent year, target year = base year + 5; each scope falls on a straight line from the base year to the residual level in the net-zero year; category A companies cover every S3 category of 5 % or more | 2040 | The most ambitious V2 target |
| SBTi V2.0 minimum: net zero 2050 | as above | as above, with the line to the residual in 2050 | 2050 | The least ambitious target SBTi validates under V2 |

"Minimum" therefore means the floor of the rulebook: the target SBTi still validates, not a
weaker standard. V1 and V2 differ mainly in how they draw the line: V1 uses fixed annual rates
from a chosen base year, V2 draws a straight line from the latest year to a residual in the
net-zero year, so an earlier net-zero year makes every five-year target steeper. Under V2 the
residual levels per scope are not yet final (sector pathways due Q4 2026); the tool uses 10 %
of the base year (ASSUMPTION).

The report also shows two reference points: the implied temperature of the planning round
without additional measures, and the temperature reached if the whole budget goes to the
cheapest measures regardless of any target.

**Why a ladder and not an optimiser.** Target ambition comes in discrete, named levels that a
board can approve and a validator can check. A continuous optimum ("1.63 °C") has no
standard behind it. The ladder keeps the choice between recognised targets and shows the
price of each step up.

**Cost model.** The gap per scope group is the forecast minus the target in the target year.
Measures that act on the group's columns close it in merit order, cheapest first, with
fractional deployment of the last measure. Cost per measure is the deployed share times its
abatement in each year from its start to the cost horizon, times its cost per tonne,
discounted to the submission year. A gap left after all listed measures is priced at the
fallback rate, ramped linearly from the submission year to the target year. Without a
fallback rate the rung counts as not closable. The report shows which share of each rung's
cost comes from the fallback rate, and flags rungs where it exceeds half: their cost reflects
the fallback price more than the listed measures.

The cost horizon is the latest target year on the ladder, the same for every rung, and the
cost limit applies to that horizon. Rungs with an earlier target year keep their measures and
fallback at target-year level until the horizon (ASSUMPTION: deployment held, no further
scale-up). Why: V1.3.1 rungs end two years later than V2.0 rungs; summing each to its own
target year made the V1.3.1 rungs look dearer only because they count more years. S1+2 and S3 are priced separately because
SBTi validates them separately: an S1+2 overachievement does not pay for an S3 gap.

Why a merit order: it is the standard MAC logic and needs only data a planning team has
(abatement and cost per measure). It assumes costs scale linearly with deployment
(ASSUMPTION). Interactions enter through `side_effects`: tonnes added or removed elsewhere
per tonne abated, by column. A faster BEV ramp, for example, cuts use-phase emissions but
raises supply chain emissions through the battery. The merit order ranks measures by cost per
net tonne inside the scope group of the gap; the MAC curve nets side effects over all scopes.
Side effects that fall into the other scope group are not charged there (ASSUMPTION). Why
cumulative: the budget question in a planning round is "how much do we spend until the
targets are due", not the cost in a single year.

**Common scale.** Each rung carries three temperature readings, so SBTi and alternative
targets sit on one axis:

- **Sector reading (primary where available).** The company's activity intensity in the target
  year against sector benchmarks, interpolated between the benchmark temperatures. For
  automakers: new-vehicle tank-to-wheel gCO2/km (WLTP) against the TPI benchmarks (1.5 °C,
  below 2 °C, national pledges), mapped to 1.5, 1.7 and 2.4 °C (`data/sector_benchmarks.csv`).
  The plan intensity is scaled by the cut each rung demands on the use phase. Why primary: it
  is the reading investors already use for the sector (TPI, Climate Action 100+), it compares
  like with like, and it does not depend on an allocation principle.
- **Budget reading (primary otherwise).** The rung's all-scope path from 2026 to 2100 against
  the company's share of the IPCC AR6 budget under `temperature_principle` (default
  grandfathering). After the target year every rung continues the pace of its own target path
  until it reaches a residual of 10 % of today's emissions; removals then neutralise the
  residual, so net emissions are zero. SDA rungs follow the sector pathway times forecast
  activity instead. The tool solves for the warming level whose
  company budget equals the path's cumulative emissions. Why: it counts every tonne, so it
  compares targets with different target years. Why the same tail for all rungs: a net-zero
  year is a pledge, not a pathway. An earlier version let SBTi rungs fall to zero by their
  net-zero year and others not; it then rated a self-derived target with fewer tonnes on every
  scope warmer than an SBTi target, because the label counted more than the cuts. Net-zero
  pledges now appear in their own column. The reading depends on the allocation principle and
  on the tail, which is why it is not primary where a sector benchmark exists. Check: under the
  same principle, a "carbon budget 1.7 °C" rung reads about 1.7 °C.
- **AR6 reading (shown for comparison).** The reduction vs 2019 in the target year against the
  AR6 category medians C1 to C8. It compresses near 1.5 °C, because C1 to C3 differ little in
  2030, so the report shows it but does not rank by it.

The report shows all three readings, because they can disagree: a carbon budget rung at
2.0 °C can read 1.7 °C on the AR6 scale, because the AR6 reading looks at one year and the
budget reading at the whole path. None of the readings is an SBTi or CDP rating.

**MAC curve.** Every run draws the marginal abatement cost curve of the additional measures in
the target year (`fig_mac.png`, `mac.csv`). Bar width is net abatement in the target year,
bar height is cost per net tonne, both after side effects. Dotted lines mark the total gap
(S1+2 plus S3) of each SBTi rung, the yellow line marks the abatement the cost limit buys,
and the dashed line marks the fallback price. Why draw it: the ladder table says which target
fits the budget; the curve shows why, and which measure carries the step from one rung to
the next. The gap lines are a reading aid only, because the ladder prices S1+2 and S3
separately and V1.3.1 rungs may have a later target year than the curve.

## Alternatives beyond SBTi

**Question.** Which recognised references can a company use when an SBTi target is out of
reach, and how credible are they?

We searched for public statements by investors, benchmark providers, standard setters and
consultancies (December 2026). No major investor or consultancy recommends lower-ambition
targets as such. What exists is a set of references that investors accept for alignment
assessments and that sit below or beside SBTi. The tool implements those it can compute from
public data:

| Reference | Who uses it | What the tool computes | Why it is in the ladder |
|---|---|---|---|
| IPCC AR6 category pathways C1 to C5 | Basis of most temperature ratings | Median GHG reduction vs 2019 in the target year | Science-based and neutral; the global median ignores sector and region, so it flatters high-growth sectors and penalises mature ones |
| Carbon budget allocation (Module 3) | Academic effort-sharing literature; ISO/DIS 14060 asks for pathways that reflect equity | Company share of the AR6 budget under grandfathering or GEVA, linear pathway | Lets the company argue its fair share explicitly |
| EU Climate Transition Benchmark rate, 7 % per year | Index providers and asset managers under Regulation (EU) 2016/1011 and Delegated Regulation (EU) 2020/1818 | 7 % per year from the most recent year | The rate applies to index portfolios, not to single companies, but many funds screen holdings against it, so it is a market reference |
| National pledges, sales-weighted | TPI "National Pledges" benchmark (TPI Centre, LSE), used by over 150 investors and by Climate Action 100+ | NDC reduction vs 2019 per region, weighted by the company's sales split | Matches the lowest TPI benchmark; it is Paris-consistent only to the extent the pledges are |
| Own target | Company | Planning round plus the full cost limit | Always feasible; shows what the money buys |

References we checked but do not compute:

- **Norges Bank Investment Management (NBIM).** Expects net zero by 2050 and "science-based"
  interim targets on scope 1, 2 and material scope 3, aligned with region- and
  industry-appropriate pathways. It encourages SBTi validation where sector guidance exists
  but, in its 2025 response to the UK DESNZ consultation, states that it does not expect each
  company to follow a 1.5 °C pathway. A well-documented well-below 2 °C target therefore meets
  NBIM's expectations. For automakers NBIM also asks for a product mix target (share of zero
  emission vehicles).
- **IIGCC Net Zero Investment Framework 2.0.** Classifies companies as "aligned" (targets and
  performance at a 1.5 °C pathway) or "aligning" (net-zero goal, science-based targets, a
  decarbonisation plan). The CFA Institute mapping counts targets rated at or below 2 °C as
  "aligning". Neither category requires SBTi validation.
- **ISO/DIS 14060 Net zero aligned organizations.** The draft closed its ballot in September
  2026. It requires a third-party pathway consistent with the Paris goals, base year 2020,
  interim targets for all scopes, and allows later net-zero dates for companies in lower-income
  countries. A self-derived budget pathway would need a published third-party pathway behind
  it. SBTi calls the ISO standard complementary.
- **Consultancies.** McKinsey, BCG and Bain publish on transition plans and abatement cost,
  not on lower-ambition target frameworks. BCG's own 2026 report reaffirms its SBTi-validated
  targets. We found no consultancy that promotes non-SBTi targets as a way to lower ambition.

Why this matters for the ladder: investors judge a non-SBTi target by its pathway and its
plan, not by its label. A fallback target should therefore name its reference pathway, show
the measures behind it, and state its implied temperature. The report does all three.
## Known weaknesses and options

Each weakness lists the options and the decision taken (December 2026).

1. **Implied temperature compresses near 1.5 °C and mixes target years.** (a) Single-year AR6
   reading. (b) Budget reading over the rung's full path to net zero. (c) Sector intensity
   benchmarks. **Decision: (c) where the sector has benchmarks, otherwise (b); (a) is shown for
   comparison.** Implemented for automotive (TPI). Other sectors fall back to (b) until their
   benchmarks are added to `data/sector_benchmarks.csv`.
2. **Costs scale linearly per measure.** (a) Linear with side effects. (b) Cost tiers per
   measure (`tiers`: shares of the abatement at rising prices). (c) The robust LP from
   `sipd.optimise` over deployment per year and scenarios. **Decision: (b) implemented; (c) held
   in reserve.** Why (b): a small input change that captures rising marginal cost and keeps the
   merit order readable. Why (c) waits: it needs ramp limits, lock-in and scenarios per measure,
   which a first planning round rarely has. Switch to (c) once those inputs exist or when the
   tiers start to drive the recommendation on their own.
3. **Side effects only within the scope group.** (a) Current behaviour. (b) Charge cross-group
   side effects to the other group's gap with a joint solve. **Decision: keep (a).** The
   material side effects (BEV battery) stay within scope 3.
4. **Gaps without a fallback price count as not closable.** (a) Warn in the report. (b) Default
   to the internal carbon price or the EU ETS forward price. **Decision: (a), implemented.**
5. **Budget pathways and AR6 categories disagree.** (a) AR6 only. (b) Show both readings per
   rung. (c) Rank budget rungs by their own temperature. **Decision: (b), implemented** (columns
   "AR6 °C" and "Budget °C" beside the primary reading).
6. **V2 rungs use linear-to-residual pathways in SDA sectors.** (a) Placeholder. (b) SBTi V2
   sector pathways once published (due Q4 2026). (c) IEA NZE sector pathways where the licence
   allows. **Decision: keep (a) until the SBTi V2 sector pathways are out, then switch to (b).**

**Plausibility check (December 2026).** A review of the three example cases found four
problems, now fixed: (1) the budget reading ranked net-zero labels above tonnes (fixed: same
tail for all rungs); (2) alternatives already achieved were recommended at zero cost (fixed:
removed and listed); (3) rungs with different target years were costed over different
horizons (fixed: one cost horizon); (4) the fallback price drove the cost of the top rungs
unseen (fixed: fallback share per rung, sensitivity in the automaker case). Still open: the
SDA placeholder pathway is shallow (about -45 % by 2040 for cement), so SDA rungs read near
2 °C on the budget scale until official sector values replace it; the V1.3.1 scope 3 boundary
is the smallest set above 67 %, not the cheapest one (in the automaker case it happens to be
the cheaper one).

## Module 1: SBTi method selection

**Question.** Which SBTi target-setting methods apply to this company, which targets are
mandatory, and what minimum ambition does each method demand?

**Rulebooks.** The tool holds two switchable rulebooks in `src/decarbtarget/data/`:

| Rulebook | Documents | Valid for submissions |
|---|---|---|
| `v1.3.1` | Corporate Net-Zero Standard V1.3.1, Near-Term Criteria V5.3.1, CNZS V1.3.1 Method Appendix V1.1 (Nov 2026) | until 31 Jan 2028 |
| `v2.0` | Corporate Net-Zero Standard V2.0 Criteria (June 2026) | from 1 Feb 2027, mandatory from 1 Feb 2028 |

During the transition window (Feb 2027 to Jan 2028) a company may choose. Module 2 treats
that choice as a decision variable.

**Inputs.** Sector, size (turnover, FTE, balance sheet), country income group, emissions by
scope and scope 3 category per year, FLAG emissions, low-carbon electricity share,
electricity growth, fossil fuel revenue share and activity data (value added, production).

### V1.3.1 logic

- Scope 1+2 target is always required. Methods: absolute contraction (ACA) combined or per
  scope, sector pathway (SDA) where sector guidance exists, renewable electricity sourcing
  (80 % by 2025, 100 % by 2030) as an alternative for scope 2.
- Scope 3 target is required when scope 3 is at least 40 % of total emissions (C4). Near-term
  coverage must reach 67 % (C6). Methods: ACA well-below 2 °C (minimum), ACA 1.5 °C,
  economic or physical intensity at 7 % per year, supplier engagement.
- FLAG target is required when FLAG emissions reach 20 % of total, or the sector is on the
  FLAG list.
- Base year no earlier than 2015, no multi-year averages unless sector guidance allows them
  (C16). Target year 5 to 10 years from submission (C17). Long-term: 90 % reduction by 2050.

**Absolute contraction, dynamic rate (Method Appendix Eq. 1 to 10).** Since April 2026 the
ACA anchors on the most recent year (MRY), not on the base year:

1. initial rate `d = NZA / (NZY - MRY)`
2. initial target `TE_i = E_MRY x (1 - d x (TY - MRY))`
3. converted to the base year `TA_c = (E_BY - TE_i) / E_BY`
4. rate from the base year `r = max(LARR_min, TA_c / (TY - BY))`
5. target `E_TY = E_BY x (1 - r x (TY - BY))`
6. ambition floor: if `r x (TY - BY) > NZA`, the target follows a straight line from the
   MRY level to the net-zero benchmark.

Parameters (Table 2): scope 1 NZA 90 % by 2050, scope 2 NZA 100 % by 2040, scope 3 1.5 °C
90 % by 2050, scope 3 well-below 2 °C 75 %, FLAG 72 % by 2050. Minimum rates: 4.2 % (scope 1,
scope 2, scope 3 1.5 °C), 2.5 % (scope 3 well-below 2 °C), 3.03 % (FLAG). A combined scope 1+2
target weights the initial rates by the MRY inventory and applies the 4.2 % floor after
aggregation (ACA FAQ 2.1, 2.2). The tests reproduce the reference rates of Appendix Table 1
(4.86 %, 5.13 %, 5.45 % for a 50:50 split; 3.00 % for scope 3 well-below 2 °C).

**Consequence for target timing.** Because the target anchors on the MRY, an early base
year with high emissions does not lower the target by itself. It only matters where the
minimum rate binds: then `E_TY = E_BY x (1 - LARR_min x (TY - BY))`, and a high `E_BY`
loosens the target. Module 2 finds these cases.

### V2.0 logic

- Company category (Table 1): Category A if turnover ≥ EUR 450 m or FTE ≥ 1,000 in any
  country; in high-income countries also if scope 1+2 ≥ 10,000 tCO2e or two of balance sheet
  ≥ EUR 25 m, turnover ≥ EUR 50 m, FTE ≥ 250. Otherwise Category B.
- Base year = most recent year with comprehensive data (C4.1). Target period five years (C9.2);
  first cycle may be shorter (C9.2a).
- Scope 1 (C10): 100 % coverage; absolute linear to residual by 2050, or intensity for sector
  activities (then a long-term scope 1 target is required, C11).
- Scope 2 (C12): low-carbon electricity alignment or absolute linear to residual. Category A
  with electricity growth above 20 % per year must set an emissions target (C12.4).
- Scope 3 (C14, C15): mandatory for Category A. Boundary = every category with ≥ 5 % of scope 3
  (categories 1 to 14). Options: overarching absolute, supplier or customer alignment,
  category or activity targets.
- Recalculation at a 5 % change per scope (C8.3).

**Linear residual.** `E_TY = E_BY x (1 - NZA x (TY - BY) / (NZY - BY))`. The V2 criteria refer
to "eligible net-zero pathways" without printing the residual levels. ASSUMPTION: we use the
V1.3.1 Appendix benchmarks (scope 1 90 % by 2050, scope 2 100 % by 2040, scope 3 90 % by
2050) without a minimum rate, because SBTi describes the V1.3.1 update as aligned with the V2
direction. VERIFY against the V2 pathway resources (final release announced for Q4 2026).

**Sector pathways (SDA).** `I_c(TY) = (I_c(BY) - I_s(2050)) x p(TY) x m(TY) + I_s(2050)` with
`p(TY) = (I_s(TY) - I_s(2050)) / (I_s(BY) - I_s(2050))` and market share parameter `m`
(Krabbe et al. 2015). The pathway values in `sda_pathways.csv` are indicative placeholders
(ASSUMPTION); replace them with the SBTi sector tool values before using results externally.

**Held open.** Financial institutions (FINZ) are recognised and routed to
`methods.finz_placeholder`. Oil and gas companies get a warning.

## Module 2: base year, target year and boundary

**Question.** Given history, the planning-round forecast and known future events, which
combination of submission year, rulebook, base year, target year and scope 3 boundary gives
the company the easiest valid target, and the most ambitious target the plan still meets?

**Events.** Each event changes selected emission columns from a year onwards, as a step or
a linear ramp (for example, a regulation that forces electrification of sold products from
2030). Structural events (M&A) flag a base year recalculation when they exceed 5 %.

**Search space.** V1.3.1 for submissions up to 2027: every base year from 2015 to the MRY
with actual data, MRY within two years of submission, every target year 5 to 10 years after
submission. V2.0 for submissions from 2027: base year = MRY, target year = MRY + 5, or shorter
in the first cycle.

**Scope 3 boundary (V1.3.1).** The tool chooses which categories to cover so that coverage
stays at or above 67 % and the covered emissions fall fastest in the forecast (exact search
up to 12 categories). This is legitimate under C6 and is the biggest lever for a company
whose regulation-driven reductions concentrate in one category. Under V2.0 the boundary is
fixed by the 5 % rule.

**Objectives.** All normalised by base year emissions, so that different target years compare:

1. `gap_pct`: forecast minus target in the target year. This is the main objective.
2. `cum_gap_pct`: forecast emissions above the linear target path, summed over the years after
   the MRY, per year. Catches targets that are met only at the last moment.
3. `achieved_larr`: the annual reduction the forecast delivers from base to target year. Among
   candidates that meet the minimum, the highest value is the most ambitious target the plan
   can carry.

The output lists the best candidate per objective (risk-free candidates only) and the Pareto set.

**Risk flags.** A base year more than 5 % above the median of its neighbours (±2 years) needs a
justification; more than 10 % is a high risk, because V1.3.1 does not accept multi-year averages.
COVID years and structural events are flagged. A candidate with a risk flag stays in the table
but is not picked.

**Limit.** The timing search uses absolute methods. SDA intensity timing is a next step.

## Module 3: carbon budgets and allocation

**Question.** Independent of SBTi: what share of the remaining global carbon budget can the
company claim under different fairness principles, and what pathway does that imply?

**Global budget.** Default: IPCC AR6 WGI (Table SPM.2, from 2020; 1.6, 1.8 and 1.9 °C from
Chapter 5 Table 5.8, VERIFY), moved to 2026 by subtracting 250 GtCO2 emitted in 2020 to 2025
(Forster et al. 2026, Sect. 9). Option: IGCC 2025 (Forster et al. 2026, Table 8, from 2026).
IGCC applies AR6 methods to new data: higher observed warming and updated non-CO2 effects.
It gives 130 GtCO2 for 1.5 °C (50 %) against 250 GtCO2 for AR6 moved to 2026. Above 2 °C the
tables are extrapolated linearly (TCRE is close to linear).

**Gas basis.** The budgets are CO2. For GHG targets we scale by global GHG / CO2 emissions in
2024 (56.8 / 43.2 = 1.31, ASSUMPTION). This treats non-CO2 gases as if they shared the CO2
budget proportionally; it is a common simplification and not a physical budget.

**Principles.** The list follows the effort-sharing literature (Höhne et al. 2014; van den
Berg et al. 2020) and the corporate downscaling review by Bjørn et al. (2021):

| Principle | Equity idea | Company share |
|---|---|---|
| `grandfathering` | status quo | company / global emissions |
| `value_added_share` | economic output | company value added / world GDP |
| `geva` | equal intensity improvement (Randers 2012) | emissions per value added fall at the global rate |
| `equal_per_capita` | equality | region population share, then company value added share in region |
| `equal_cumulative_per_capita` | equality plus responsibility since 1990 | as above, minus past overuse |
| `contraction_convergence` | gradual move from status quo to equality | shares converge by 2050 |
| `ability_to_pay` | capability | per capita share x (GDP per capita / world)^-1/3 |
| `greenhouse_development_rights` | responsibility and capacity (Baer et al. 2008) | BAU minus RCI x global mitigation need |

Each company budget turns into a linear pathway to zero that uses the budget exactly.

**Why several principles.** No principle is neutral. Grandfathering rewards past emitters;
per capita principles favour populous, poor regions; responsibility-based principles often
give industrialised regions a negative budget. Showing the spread is more honest than picking
one. For companies, grandfathering and GEVA are the common choices; the region-based
principles answer "what if the company carried its home region's fair share".

**Limits.** Region data in `regions.csv` are indicative and rounded (ASSUMPTION); replace them
with GCB, UN WPP and IMF series for external use. Region-based principles allocate
production-based budgets and fit scope 1+2, not scope 1+2+3.

## Module 4: temperature alignment of the planning round

**Question.** Which warming level is the current planning round consistent with?

**Plan.** History plus forecast (events applied) from 2026, extended after the plan horizon
by a tail: `trend` (linear trend of the last five plan years, floored at zero; default),
`constant` or `net_zero` (to 10 % residual in the net-zero year, then zero). The tail drives
the result for short plans, so the report states it.

**(a) Budget-based.** Sum plan emissions from 2026 to 2100 and find the temperature at which
the company budget (Module 3, chosen principle) equals that sum. This answers "what warming
follows if everyone behaved like this plan". Reported for AR6 and IGCC side by side, because
the source alone moves the result by about 0.05 to 0.1 °C. This is the main method: it is
physically grounded (cumulative CO2 drives warming) and consistent with Module 3.

**(b) Pathway-based.** Two checks against IPCC scenarios:

- *AR6 categories:* company reduction from 2019 in 2030, 2040 and 2050 against the median
  reductions of categories C1 to C8 (AR6 WGIII Table SPM.2), interpolated to the median peak
  warming. 2019 is the modelled base year of AR6. Simple and transparent, but it applies the
  global average pace to every company and ignores sector differences.
- *CDP-WWF regression (V1, 2020):* `T = intercept + slope x LAR` with mid-term (≤ 15 years)
  2.70 and -0.31 and long-term (≤ 30 years) 2.84 and -0.48 (scenario set 4, Kyoto gases).
  This is the market standard for temperature ratings. Version 1.5 (2024) re-fits on AR6;
  its parameters were not available in this build, so VERIFY before quoting.

**Reading the result.** The methods disagree by design. The budget method penalises late
action (cumulative), the pathway methods look at milestone years. A plan that is late but
steep looks better on pathways than on budgets. The report gives the range and median.

## Sources

- SBTi (2026): Corporate Net-Zero Standard V1.3.1, Criteria V1.3.1, Method Appendix V1.1; ACA FAQs V1.0.
- SBTi (2026): Corporate Net-Zero Standard V2.0 Criteria; Main Changes Document.
- IPCC (2021): AR6 WGI SPM Table SPM.2; Chapter 5 Table 5.8. IPCC (2022): AR6 WGIII SPM Table SPM.2.
- Forster, P. M. et al. (2026): Indicators of Global Climate Change 2025. ESSD 18, 3889-3933.
- CDP and WWF (2020): Temperature Rating Methodology V1.
- Krabbe, O. et al. (2015): Aligning corporate greenhouse-gas emissions targets with climate goals. Nature Climate Change 5, 1057-1060.
- Randers, J. (2012): Greenhouse gas emissions per unit of value added (GEVA). Energy Policy 48, 46-55.
- Höhne, N., den Elzen, M., Escalante, D. (2014): Regional GHG reduction targets based on effort sharing. Climate Policy 14, 122-147.
- van den Berg, N. J. et al. (2020): Implications of various effort-sharing approaches for national carbon budgets. Climatic Change 162, 1805-1822.
- Baer, P. et al. (2008): The Greenhouse Development Rights Framework.
- European Commission (2020): Delegated Regulation (EU) 2020/1818 on minimum standards for EU Climate Transition and Paris-aligned Benchmarks.
- TPI Centre (2023): Carbon Performance assessment of automobile manufacturers, methodology note v6.0, Table 1.
- UNEP (2025): Emissions Gap Report 2025 (warming under full NDC implementation).
- TPI Centre (2025): State of the Corporate Transition 2025; Carbon Performance methodology (benchmarks 1.5 °C, Below 2 °C, National Pledges).
- NBIM (2025): Climate change expectations of companies; response to the DESNZ consultation on transition plan requirements (16 Sept 2025).
- IIGCC / PAII (2024): Net Zero Investment Framework 2.0; CFA Institute (2025): Aligning Investments with the Paris Agreement.
- ISO (2026): ISO/DIS 14060 Net zero aligned organizations (draft, enquiry stage).
- UNFCCC (2024, 2025): NDC synthesis reports.
- Bjørn, A., Lloyd, S., Matthews, D. (2021): From the Paris Agreement to corporate climate commitments. Environmental Research Letters 16, 054019.
