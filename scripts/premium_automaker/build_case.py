"""Build the case file for the anonymised premium automaker (case 1).

Sources (public, read in Dec 2026; company documents are not named, to keep the case anonymised):
  [AR]  company annual report 2025, sustainability statement (ESRS E1): scope 1/2/3 by category,
        base year 2019, 2030 targets, internal carbon price, supply chain measures.
  [GRI] company GRI supplement 2022: carbon footprint 2019-2022 (old method, used for trends).
  [IR]  company investor presentation Nov 2026 and annual conference Mar 2026: deliveries,
        regional split, BEV shares, BEV target for 2030.
  [IP]  company climate implementation plan 2026: levers, verified supply chain reductions.
  [EU]  Regulation (EU) 2019/631 as amended: excess emissions premium 95 EUR per g/km, which over
        200,000 km gives 475 EUR/t (the company uses the same conversion as internal carbon price).
  [VDA] VDA 900-100: 200,000 km lifetime mileage for use-phase accounting.
Everything not read from these sources is marked ASSUMPTION. All inputs rounded to two
significant figures. Run: python scripts/premium_automaker/build_case.py
"""

from __future__ import annotations

from pathlib import Path

import yaml

OUT = Path(__file__).resolve().parents[2] / "examples" / "premium_automaker.yaml"


def r2(x: float) -> float:
    """Round to two significant figures."""
    if x == 0:
        return 0.0
    from math import floor, log10
    return float(round(x, -int(floor(log10(abs(x)))) + 1))


# ---------------------------------------------------------------- history (tCO2e)
# 2019, 2024, 2025 from [AR] (restated, targeted scopes); 2020-2022 trend from [GRI] scaled to the
# restated level; 2023 interpolated (ASSUMPTION). Scope 2 market-based (the company's target basis;
# the tool's default is location-based, ASSUMPTION documented in the case write-up).
HIST = {  # s1, s2, cat1, cat2, cat4, cat6, cat7, cat11, cat12
    2019: (0.68e6, 0.52e6, 36e6, 6.0e6, 1.6e6, 0.13e6, 0.15e6, 111e6, 1.3e6),
    2020: (0.68e6, 0.40e6, 32e6, 6.0e6, 1.3e6, 0.03e6, 0.17e6, 99e6, 1.2e6),
    2021: (0.70e6, 0.33e6, 35e6, 6.0e6, 1.9e6, 0.03e6, 0.14e6, 100e6, 1.3e6),
    2022: (0.69e6, 0.25e6, 36e6, 6.0e6, 2.3e6, 0.07e6, 0.15e6, 93e6, 1.4e6),
    2023: (0.68e6, 0.20e6, 34e6, 6.0e6, 2.6e6, 0.07e6, 0.15e6, 90e6, 1.4e6),
    2024: (0.67e6, 0.16e6, 33e6, 6.0e6, 2.9e6, 0.06e6, 0.15e6, 89e6, 1.4e6),
    2025: (0.67e6, 0.14e6, 32e6, 6.0e6, 2.5e6, 0.06e6, 0.15e6, 85e6, 1.4e6),
}
CATS = [1, 2, 4, 6, 7, 11, 12]

# ---------------------------------------------------------------- planning round drivers
DELIV_2025 = 2.46e6                                  # [IR]
GROWTH = 0.01                                        # ASSUMPTION: slight growth per [IR] outlook
# BEV share in the planning round: below the ">50 % by 2030" ambition in [IR], because the company's
# own 2030 scope 3 target (108 Mt) implies a slower ramp (ASSUMPTION, calibrated to land the plan
# slightly below that target). Reaching the stated ambition is modelled as a measure.
BEV = {2025: 0.18, 2026: 0.19, 2027: 0.22, 2028: 0.27, 2029: 0.32, 2030: 0.38,
       2035: 0.60, 2040: 0.80}
PHEV = {2025: 0.08, 2026: 0.10, 2030: 0.10, 2035: 0.05, 2040: 0.02}            # ASSUMPTION
KM = 200_000                                         # [VDA]
GRID_2025, GRID_DECLINE = 384.0, 0.025               # g/kWh sales-weighted; ASSUMPTION (IEA-type trend)
KWH_PER_KM = 0.18                                    # incl. charging losses; ASSUMPTION
ICE_IMPROVE = 0.015                                  # per year; ASSUMPTION
PHEV_FACTOR = 0.55                                   # PHEV WTW relative to ICE before 2027; ASSUMPTION
WTT_SHARE = 0.20                                     # well-to-tank share of ICE WTW; ASSUMPTION (JEC-type)
SC_ICE_DECLINE = 0.03                                # supply chain per vehicle, planned programme; ASSUMPTION
BEV_SC_PREMIUM = {2025: 1.45, 2030: 1.25, 2040: 1.15}  # BEV vs ICE supply chain; ASSUMPTION


def interp(d: dict, y: int) -> float:
    ks = sorted(d)
    if y <= ks[0]:
        return d[ks[0]]
    if y >= ks[-1]:
        return d[ks[-1]]
    for a, b in zip(ks, ks[1:]):
        if a <= y <= b:
            return d[a] + (d[b] - d[a]) * (y - a) / (b - a)
    raise ValueError(y)


def mix(y: int) -> tuple[float, float, float]:
    b, p = interp(BEV, y), interp(PHEV, y)
    return b, p, 1 - b - p


# calibrate ICE well-to-wheel g/km so that 2025 use phase matches [AR] (85 Mt)
b25, p25, i25 = mix(2025)
bev_g_25 = KWH_PER_KM * GRID_2025
ICE_G_2025 = (85e6 / DELIV_2025 / KM * 1e6 - b25 * bev_g_25) / (p25 * PHEV_FACTOR + i25)
# calibrate ICE supply chain t/vehicle so that 2025 cat 1 matches [AR] (32 Mt)
SC_ICE_2025 = 32e6 / DELIV_2025 / (i25 + p25 * 1.1 + b25 * BEV_SC_PREMIUM[2025])


def forecast_year(y: int) -> dict:
    n = y - 2025
    d = DELIV_2025 * (1 + GROWTH) ** n
    b, p, i = mix(y)
    ice = ICE_G_2025 * (1 - ICE_IMPROVE) ** n
    bev = KWH_PER_KM * GRID_2025 * (1 - GRID_DECLINE) ** n
    use = d * KM * (b * bev + p * PHEV_FACTOR * ice + i * ice) / 1e6
    sc_ice = SC_ICE_2025 * (1 - SC_ICE_DECLINE) ** n
    sc = d * sc_ice * (i + p * 1.1 + b * interp(BEV_SC_PREMIUM, y))
    s1 = 0.67e6 * 0.98 ** n                           # planned efficiency, heat (ASSUMPTION)
    s2 = max(0.03e6, 0.14e6 - 0.02e6 * n)             # 100 % renewable electricity by about 2030
    f = d / DELIV_2025
    return {"s1": r2(s1), "s2": r2(s2),
            "s3": {1: r2(sc), 2: r2(6.0e6 * f), 4: r2(2.5e6 * f * 0.98 ** n), 6: r2(0.06e6), 7: r2(0.15e6),
                   11: r2(use), 12: r2(1.4e6 * f)}}


def build() -> dict:
    hist = {y: {"s1": v[0], "s2": v[1], "s3": dict(zip(CATS, v[2:]))} for y, v in HIST.items()}
    fc = {y: forecast_year(y) for y in range(2026, 2041)}
    deliveries = {y: r2(DELIV_2025 * (1 + GROWTH) ** (y - 2025)) for y in range(2026, 2041)}
    deliveries.update({2019: 2.5e6, 2020: 2.3e6, 2021: 2.5e6, 2022: 2.4e6, 2023: 2.6e6, 2024: 2.5e6, 2025: 2.5e6})
    activity = {y: {"production": deliveries[y], "value_added_usd": r2(3.5e10 * deliveries[y] / 2.5e6)}
                for y in sorted(deliveries)}
    # new-fleet tank-to-wheel intensity (gCO2/km, WLTP basis) for the TPI-type sector reading
    for y in range(2025, 2041):
        b, p, i = mix(y)
        ice_ttw = ICE_G_2025 * (1 - WTT_SHARE) * (1 - ICE_IMPROVE) ** (y - 2025)
        activity[y]["ttw_gco2_km"] = r2(ice_ttw * (i + p * PHEV_FACTOR))
    measures = [
        # name, scope, cats, start, ramp, abatement t/yr at full effect, EUR/t or tiers, side effects (ASSUMPTION)
        ("Plants: on-site PV and PPAs, remaining sites", "s2", None, 2027, 2, 0.05e6, 10, None),
        ("Supplier renewable electricity, n-tier extension", "s3", [1], 2027, 3, 2.0e6, 15, None),
        ("Battery cells: renewable power and recycled content", "s3", [1], 2027, 3, 1.8e6, 35, None),
        ("Secondary and low-carbon aluminium", "s3", [1], 2027, 4, 1.5e6, 40, None),
        ("Low-carbon steel beyond current contracts", "s3", [1], 2028, 4, 1.2e6, [(0.5, 80), (0.5, 140)], None),
        ("Logistics: rail, e-trucks, HVO", "s3", [4], 2027, 4, 0.6e6, 120, None),
        ("Plants: heat electrification and geothermal", "s1", None, 2028, 4, 0.25e6, 130, None),
        ("BEV share 10 pp above plan (pricing, incentives)", "s3", [11], 2028, 3, 6.8e6, [(0.5, 110), (0.5, 190)],
         {1: 0.14}),
        ("ICE efficiency: 48 V and full hybrids", "s3", [11], 2028, 3, 2.0e6, [(0.5, 180), (0.5, 320)], None),
    ]
    mlist = []
    for name, scope, cats, start, ramp, ab, cost, side in measures:
        m = {"name": name, "scope": scope, "start_year": start, "ramp_years": ramp, "abatement_t": r2(ab)}
        if isinstance(cost, list):    # cost tiers: (share of abatement, EUR/t), rising marginal cost
            m["tiers"] = [{"share": sh, "cost_eur_per_t": float(ct)} for sh, ct in cost]
        else:
            m["cost_eur_per_t"] = float(cost)
        if cats:
            m["categories"] = cats
        if side:
            m["side_effects"] = side
        mlist.append(m)
    return {
        "company": {
            "name": "Premium automaker (anonymised)", "sector": "automotive", "country_income": "high",
            "region": "Germany", "turnover_eur": 1.3e11, "fte": 1.6e5, "balance_sheet_eur": 2.6e11,
            "submission_year": 2027, "submission_years": [2027, 2028], "net_zero_year": 2050,
            "first_cycle": True, "lce_share": 0.5, "electricity_growth": 0.02,
            "sales_regions": {"EU27": 0.41, "USA": 0.17, "China": 0.25, "World": 0.17},
        },
        "emissions": {"history": hist, "forecast": fc},
        "activity": activity,
        "events": [
            {"name": "EU PHEV utility factor update (Euro 6e-bis)", "year": 2027, "kind": "step",
             "change": 0.025, "scope": "s3", "categories": [11], "structural": False, "in_forecast": False},
            {"name": "EU 2035 fleet target for new cars", "year": 2033, "kind": "ramp", "ramp_years": 3,
             "change": -0.15, "scope": "s3", "categories": [11], "structural": False, "in_forecast": True},
        ],
        "cost": {"max_additional_eur": 1.5e9, "discount_rate": 0.07, "fallback_eur_per_t": 475.0},
        "measures": mlist,
    }


HEADER = """# Case 1: anonymised premium automaker (public data, rounded to two significant figures).
# Generated by scripts/premium_automaker/build_case.py; edit the script, not this file.
# History: company annual reports (restated 2019 base, 2024, 2025); 2020-2023 partly ASSUMPTION.
# Forecast: planning round rebuilt from public guidance (deliveries, BEV share) plus ASSUMPTION drivers.
# Scope 2 is market-based (the company's target basis). Measures, costs and the cost limit: ASSUMPTION.
# Fallback price 475 EUR/t: EU fleet excess emissions premium over 200,000 km.
"""

if __name__ == "__main__":
    OUT.write_text(HEADER + yaml.safe_dump(build(), sort_keys=False, width=120), encoding="utf-8")
    print(f"written {OUT}  (ICE WTW 2025 {ICE_G_2025:.0f} g/km, ICE supply chain {SC_ICE_2025:.1f} t/vehicle)")
