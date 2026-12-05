"""Ladder pick across cost limits and BEV scenarios for the premium automaker case.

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


if __name__ == "__main__":
    main()
