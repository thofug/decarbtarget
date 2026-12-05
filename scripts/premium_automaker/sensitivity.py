"""Ladder pick across cost limits and BEV scenarios, and across fallback prices, for the
premium automaker case.

Run: python scripts/premium_automaker/sensitivity.py  (prints a Markdown table)
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import build_case as bc  # noqa: E402

from decarbtarget.inputs import company_from_dict  # noqa: E402
from decarbtarget.ladder import build_ladder, recommend  # noqa: E402

SCENARIOS = {  # BEV share of deliveries; ASSUMPTION
    "BEV delayed (28 % in 2030)": {2025: 0.18, 2026: 0.19, 2027: 0.20, 2028: 0.22, 2029: 0.25, 2030: 0.28,
                                    2035: 0.45, 2040: 0.65},
    "Planning round (38 % in 2030)": dict(bc.BEV),
    "Stated ambition (50 % in 2030)": {2025: 0.18, 2026: 0.20, 2027: 0.26, 2028: 0.33, 2029: 0.41,
                                       2030: 0.50, 2035: 0.70, 2040: 0.85},
}
LIMITS = [0.0, 0.05e9, 0.2e9, 0.5e9, 1.0e9, 1.5e9, 2.0e9, 6.0e9, 12e9]
FALLBACKS = [250.0, 475.0, 700.0]   # EUR/t: low case, internal carbon price (base), high case; ASSUMPTION


def short(label: str) -> str:
    return (label.replace("SBTi ", "").replace(": 1.5 °C all scopes, net zero", " NZ")
            .replace(" minimum: S1+2 1.5 °C, S3 well-below 2 °C", " minimum")
            .replace("V2.0: net zero", "V2.0 NZ").replace("V2.0 minimum: net zero 2050", "V2.0 minimum (NZ 2050)")
            .replace("Own target: planning round + full cost limit", "own target"))


def main() -> None:
    base_bev = dict(bc.BEV)
    head = "| Cost limit | " + " | ".join(SCENARIOS) + " |"
    lines = [head, "|---|" + "---|" * len(SCENARIOS)]
    cells: dict = {}
    for name, bev in SCENARIOS.items():
        bc.BEV.clear()
        bc.BEV.update(bev)
        d = bc.build()
        for lim in LIMITS:
            dd = copy.deepcopy(d)
            dd["cost"]["max_additional_eur"] = lim
            c = company_from_dict(dd)
            lad = build_ladder(c)
            rec = recommend(c, lad)
            p = rec["pick"]
            cells[(lim, name)] = "-" if p is None else (
                f"{short(p['label'])}, {p['implied_temp']:.2f} °C" + (" (non-SBTi)" if rec["redirected"] else ""))
        plan = rec["plan_temp"]
        cells[("plan", name)] = f"plan alone {plan:.2f} °C"
    bc.BEV.clear()
    bc.BEV.update(base_bev)
    for lim in LIMITS:
        lines.append(f"| {lim / 1e9:.2g} bn EUR | " + " | ".join(cells[(lim, n)] for n in SCENARIOS) + " |")
    lines.append("| (no measures) | " + " | ".join(cells[("plan", n)] for n in SCENARIOS) + " |")
    print("\n".join(lines))
    fallback_table(bc.build())


def fallback_table(d: dict) -> None:
    """Cost of each SBTi rung and the pick at the case's own limit, per fallback price."""
    res = {}
    for fb in FALLBACKS:
        dd = copy.deepcopy(d)
        dd["cost"]["fallback_eur_per_t"] = fb
        c = company_from_dict(dd)
        lad = build_ladder(c)
        res[fb] = (lad, recommend(c, lad))
    lad0 = res[FALLBACKS[0]][0]
    print("\n| Rung | " + " | ".join(f"{fb:.0f} EUR/t" for fb in FALLBACKS) + " |")
    print("|---|" + "---|" * len(FALLBACKS))
    for label in lad0.loc[lad0["family"] == "SBTi", "label"]:
        cells = []
        for fb in FALLBACKS:
            r = res[fb][0].set_index("label").loc[label]
            cells.append(f"{r['cost_eur'] / 1e9:.1f} bn ({r['fallback_share']:.0%} fallback)")
        print(f"| {short(label)} | " + " | ".join(cells) + " |")
    print("| **Pick at the case limit** | " + " | ".join(
        short(res[fb][1]["pick"]["label"]) if res[fb][1]["pick"] is not None else "-" for fb in FALLBACKS) + " |")


if __name__ == "__main__":
    main()
