"""From reconciled data to the optimiser's case dictionary (adapters A to C, no LLM).

Disclosed values go in as they are (tCO2e, with citations upstream). Everything else is an
assumption with an id (A1, A2, ...), a value, a basis and an approval status; ``propose``
makes the list, the user approves or edits it (``approval.py``), and ``build_case`` reads the
approved values. So every input the optimiser sees is either disclosed or in that list.

Why these defaults:

- Trend forecast: realised compound rate per scope, clipped to [-15 %, +5 %] a year. It answers
  "what if the company keeps its pace", the credibility case.
- Stated forecast: a straight line from the latest year to each disclosed target, then to a
  10 % residual in the net-zero year. It is the company's own claim.
- Budget: average disclosed climate capex per year times five, the optimiser's cost horizon is
  of that order. Capex is not additional cost, so the 0.5x and 2x variants show how much the
  pick depends on it.
- Fallback price: the EU ETS level, because a company that cannot abate can at least price the
  rest at the carbon market level.
"""

from __future__ import annotations

import csv
import datetime as dt
from importlib import resources

from .evidence import group_series, rates
from .units import EUR_USD, to_count, to_eur

TREND_CLIP = (-0.15, 0.05)
HORIZON = 2050
EU27 = {"austria", "belgium", "bulgaria", "croatia", "cyprus", "czech republic", "czechia", "denmark", "estonia",
        "finland", "france", "greece", "hungary", "ireland", "italy", "latvia", "lithuania", "luxembourg",
        "malta", "netherlands", "poland", "portugal", "romania", "slovakia", "slovenia", "spain", "sweden"}
REGION_KEYS = {"germany": "Germany", "deutschland": "Germany", "switzerland": "Switzerland", "schweiz": "Switzerland",
               "united states": "USA", "usa": "USA", "us": "USA", "china": "China", "india": "India", "japan": "Japan"}
LOW_INCOME = {"China", "India"}   # "other" in the SBTi sense (not high-income); VERIFY per World Bank list
VA_RATIO = {"automotive": 0.20, "chemicals": 0.30, "cement": 0.35, "iron_steel": 0.25, "ict": 0.45,
            "pharma": 0.50, "cross_sector": 0.35}   # ASSUMPTION: value added / revenue, indicative
ETS_EUR = 75.0   # EU ETS allowance price, order of magnitude 2025 (VERIFY)


# ---- library ----------------------------------------------------------------------------------

def measure_library() -> list[dict]:
    text = resources.files("decarbtarget").joinpath("data/measure_library.csv").read_text()
    rows = [r for r in csv.DictReader(line for line in text.splitlines() if not line.startswith("#"))]
    for r in rows:
        r["categories"] = [int(x) for x in r["categories"].split(";") if x]
        for k in ("share", "cost_low", "cost_high"):
            r[k] = float(r[k])
        for k in ("start_offset", "ramp_years"):
            r[k] = int(r[k])
    return rows


# ---- history ----------------------------------------------------------------------------------

def _latest_profile(rec: dict) -> tuple[int, dict]:
    fy = max(rec["profiles"])
    return fy, rec["profiles"][fy]


def history(rec: dict, s2_basis: str) -> tuple[dict[int, dict], list[str]]:
    """``{fy: {"s1", "s2", "s3": {cat: t}}}`` for years with scope 1 and scope 2; notes on fills."""
    s = rec["series"]
    s2key = "scope2_location" if s2_basis == "location" else "scope2_market"
    cats = sorted({int(k[3:]) for k in s if k.startswith("s3_")})
    years = sorted(set(s.get("scope1", {})) & set(s.get(s2key, {})))
    notes, out = [], {}
    split_years = [y for y in years if any(y in s.get(f"s3_{c}", {}) for c in cats)]
    for y in years:
        row = {"s1": s["scope1"][y]["value"], "s2": s[s2key][y]["value"], "s3": {}}
        have = {c: s[f"s3_{c}"][y]["value"] for c in cats if y in s.get(f"s3_{c}", {})}
        total = s.get("scope3_total", {}).get(y, {}).get("value")
        if have:
            row["s3"] = have
        elif total and split_years:
            ref = min(split_years, key=lambda x: abs(x - y))
            refv = {c: s[f"s3_{c}"][ref]["value"] for c in cats if ref in s[f"s3_{c}"]}
            tot = sum(refv.values())
            row["s3"] = {c: total * v / tot for c, v in refv.items()} if tot else {}
            notes.append(f"FY{y}: scope 3 total split by the FY{ref} category shares")
        elif total:
            row["s3"] = {1: total}
            notes.append(f"FY{y}: no scope 3 categories disclosed; total put in category 1")
        out[y] = row
    _fill_gaps(out, notes)
    return out, notes


def _fill_gaps(out: dict[int, dict], notes: list[str]) -> None:
    """A year without any scope 3 value (often a base year printed only as a comparative) takes the
    nearest year's scope 3; a category missing in a year takes the nearest year's value for that
    category. Without this, scope 3 would read as zero there and fake a jump (ASSUMPTION)."""
    full = [y for y, r in out.items() if r["s3"]]
    if not full:
        return
    for y, r in out.items():
        if not r["s3"]:
            ref = min(full, key=lambda x: (abs(x - y), -x))
            r["s3"] = dict(out[ref]["s3"])
            notes.append(f"FY{y}: no scope 3 disclosed; FY{ref} scope 3 carried (ASSUMPTION)")
    cats = sorted({c for r in out.values() for c in r["s3"]})
    for c in cats:
        have = [y for y, r in out.items() if c in r["s3"]]
        for y, r in out.items():
            if c not in r["s3"]:
                ref = min(have, key=lambda x: (abs(x - y), -x))
                r["s3"][c] = out[ref]["s3"][c]
                notes.append(f"FY{y}: scope 3 category {c} not disclosed; FY{ref} value carried (ASSUMPTION)")


# ---- assumptions ------------------------------------------------------------------------------

def _item(field, value, basis, source="assumption", unit=""):
    return {"field": field, "value": value, "unit": unit, "basis": basis, "source": source, "status": "pending"}


def _region(country: str | None) -> tuple[str, str]:
    c = (country or "").strip().lower()
    if c in REGION_KEYS:
        return REGION_KEYS[c], f"headquarters country '{country}'"
    if c in EU27:
        return "EU27", f"headquarters country '{country}' is in the EU"
    return "World", f"headquarters country '{country}' has no row in data/regions.csv; World used"


def _sales_regions(profile: dict) -> dict[str, float]:
    out: dict[str, float] = {}
    for r in profile.get("revenue_by_region") or []:
        if "%" not in r["unit"]:
            continue
        n = r["region"].lower()
        key = ("USA" if any(k in n for k in ("united states", "usa", "america")) else
               "China" if "china" in n else
               "EU27" if any(k in n for k in ("europe", "germany", "eu")) else "World")
        out[key] = out.get(key, 0.0) + r["value"] / 100
    tot = sum(out.values())
    return {k: round(v / tot, 2) for k, v in out.items()} if tot > 0 else {}


def capex_budget(rec: dict) -> tuple[float | None, str]:
    per_year: dict[int, float] = {}
    for cx in rec["capex"]:
        eur, _ = to_eur(cx["value"], cx["unit"])
        if eur:
            per_year[cx["fiscal_year"]] = max(per_year.get(cx["fiscal_year"], 0.0), eur)
    if not per_year:
        return None, "no climate capex in a currency unit disclosed"
    avg = sum(per_year.values()) / len(per_year)
    yrs = ", ".join(f"FY{y}" for y in sorted(per_year))
    return avg * 5, f"average disclosed climate capex per year ({yrs}) times 5 years"


def propose(rec: dict, ev: list[dict], sector: tuple[str, str], today: dt.date | None = None) -> list[dict]:
    """Assumption list for the user to approve. ``sector`` is (key, basis)."""
    today = today or dt.date.today()
    fy, prof = _latest_profile(rec)
    items = [_item("sector", sector[0], sector[1], source="judged")]
    region, basis = _region(prof.get("headquarters_country"))
    items.append(_item("region", region, basis, source="judged"))
    items.append(_item("country_income", "other" if region in LOW_INCOME else "high",
                       f"derived from region {region}"))
    sr = _sales_regions(prof)
    if sr:
        items.append(_item("sales_regions", sr, f"FY{fy} revenue by region mapped to EU27/USA/China/World"))
    rev = prof.get("revenue") or {}
    eur, cur = to_eur(rev.get("value"), rev.get("unit", ""))
    if eur is None:
        items.append(_item("turnover_eur", None, "revenue not disclosed in a known currency; enter it", unit="EUR"))
    elif cur != "EUR":
        items.append(_item("turnover_eur", round(eur, -6), f"FY{fy} revenue in {cur} at the 2025 average rate "
                           "(units.FX_EUR, VERIFY)", source="disclosed + FX", unit="EUR"))
    emp = prof.get("employees") or {}
    if emp.get("value") is None:
        items.append(_item("fte", None, "employees not disclosed; enter them"))
    items.append(_item("submission_year", today.year + 1, "next calendar year"))
    nz = [t for t in rec["targets"] if t["net_zero"]]
    if not nz:
        items.append(_item("net_zero_year", 2050, "no net-zero target disclosed; SBTi latest year"))
    s = rec["series"]
    loc_years = set(s.get("scope2_location", {}))
    if not loc_years and s.get("scope2_market"):
        items.append(_item("s2_basis", "market", "no location-based scope 2 disclosed; the optimiser expects "
                           "location-based, so market-based stands in"))
    else:
        items.append(_item("s2_basis", "location", "optimiser rule: scope 2 is location-based", source="rule"))
    g = {}
    for key, parts in (("s1", ["scope1"]), ("s2", ["scope2_location" if loc_years else "scope2_market"]),
                       ("s3", ["scope3_total"])):
        r = rates(group_series(s, parts))
        g[key] = None if r is None else round(min(max(r["cagr"], TREND_CLIP[0]), TREND_CLIP[1]), 4)
    items.append(_item("trend_rates", {k: (v if v is not None else 0.0) for k, v in g.items()},
                       "realised compound annual rate over the reported years, clipped to [-15 %, +5 %]; "
                       "0 where fewer than two years", unit="per year"))
    items.append(_item("stated_residual", 0.10, "share of the latest year left in the net-zero year "
                       "(SBTi net-zero standard: at least 90 % reduction)", unit="share"))
    sec = sector[0]
    items.append(_item("value_added_ratio", VA_RATIO.get(sec, VA_RATIO["cross_sector"]),
                       "value added / revenue, indicative sector ratio", unit="share"))
    items.append(_item("growth", 0.02, "real growth of value added after the latest year", unit="per year"))
    b, basis = capex_budget(rec)
    if b is None:
        tv = eur or 0.0
        b, basis = round(tv * 0.005 * 5, -6) or None, f"{basis}; 0.5 % of revenue per year times 5 years"
    items.append(_item("budget_eur", round(b, -6) if b else None, basis + "; variants 0.5x and 2x", unit="EUR"))
    items.append(_item("fallback_eur_per_t", ETS_EUR, "no internal carbon price extracted; EU ETS level", unit="EUR/t"))
    items.append(_item("discount_rate", 0.05, "real discount rate for measure costs", unit="per year"))
    lib = [m for m in measure_library() if m["sector"] in ("*", sec)]
    items.append(_item("measures", [m["name"] for m in lib],
                       "data/measure_library.csv rows for this sector; delete names to drop measures"))
    for i, it in enumerate(items, 1):
        it["id"] = f"A{i}"
    return items


def values(items: list[dict]) -> dict:
    return {it["field"]: it["value"] for it in items}


# ---- forecasts --------------------------------------------------------------------------------

def _trend(last: dict, last_year: int, g: dict) -> dict[int, dict]:
    out = {}
    for t in range(last_year + 1, HORIZON + 1):
        n = t - last_year
        out[t] = {"s1": last["s1"] * (1 + g["s1"]) ** n, "s2": last["s2"] * (1 + g["s2"]) ** n,
                  "s3": {c: v * (1 + g["s3"]) ** n for c, v in last["s3"].items()}}
    return out


def _interp(points: list[tuple[int, float]], t: int) -> float:
    pts = sorted(points)
    if t >= pts[-1][0]:
        return pts[-1][1]
    for (a, va), (b, vb) in zip(pts, pts[1:]):
        if a <= t <= b:
            return va + (vb - va) * (t - a) / (b - a)
    return pts[0][1]


def stated_paths(ev: list[dict], last_year: int, nz_year: int, residual: float) -> tuple[dict, list[str]]:
    """Multipliers relative to the latest year per group ('s12', 's3'), from assessed targets."""
    groups: dict[str, list[tuple[int, float]]] = {}
    notes = []
    for e in ev:
        if e["kind"] != "target_delivery" or not e.get("assessed") or e["net_zero"]:
            continue
        if e["target_year"] <= last_year:
            continue
        ratio = e["target_value"] / e["last_value"] if e["last_value"] else None
        if ratio is None:
            continue
        key = e["series"]
        grp = ["s12"] if key.startswith("s12") else ["s3"] if key == "s3" else ["s12", "s3"] if key.startswith("s123") \
            else []
        if not grp:
            notes.append(f"{e['id']}: target on {key} is not used for the stated path (category-level)")
        for g in grp:
            groups.setdefault(g, []).append((e["target_year"], min(ratio, 1.0)))
            notes.append(f"stated {g}: {e['id']} ({e['scope_coverage']} -{e['reduction_pct']} % by {e['target_year']})")
    has_nz = any(e["kind"] == "target_delivery" and e["net_zero"] for e in ev)
    out = {}
    for g, pts in groups.items():
        pts = sorted(dict(pts).items())
        pts = [(last_year, 1.0)] + pts
        if has_nz and nz_year > pts[-1][0]:
            pts.append((nz_year, residual))
        out[g] = pts
    return out, notes


def forecast(hist: dict, mode: str, vals: dict, ev: list[dict], nz_year: int) -> tuple[dict, list[str]]:
    ly = max(hist)
    last = hist[ly]
    base = _trend(last, ly, vals["trend_rates"])
    if mode == "trend":
        return base, [f"trend forecast from FY{ly}"]
    paths, notes = stated_paths(ev, ly, nz_year, vals["stated_residual"])
    for t, row in base.items():
        if "s12" in paths:
            m = _interp(paths["s12"], t)
            row["s1"], row["s2"] = last["s1"] * m, last["s2"] * m
        if "s3" in paths:
            m = _interp(paths["s3"], t)
            row["s3"] = {c: v * m for c, v in last["s3"].items()}
    missing = [g for g in ("s12", "s3") if g not in paths]
    if missing:
        notes.append(f"stated forecast: no absolute target for {', '.join(missing)}; trend used there")
    return base, notes


# ---- measures ---------------------------------------------------------------------------------

def _lever_share(rec: dict, key: str) -> tuple[float | None, str]:
    if key != "renewable_electricity":
        return None, ""
    rows = [lv for lv in rec["levers"] if "renewable" in lv["name"].lower()
            and any(w in lv["name"].lower() + lv["kpi"].lower() for w in ("electric", "power"))
            and "%" in lv["unit"]]
    if not rows:
        return None, ""
    lv = max(rows, key=lambda r: r["fiscal_year"])
    return lv["value"] / 100, f"FY{lv['fiscal_year']} renewable electricity share {lv['value']} % (p. {lv['citation']['page']})"


def measures(rec: dict, hist: dict, names: list[str], sector: str) -> tuple[list[dict], list[str]]:
    ly = max(hist)
    last = hist[ly]
    out, notes = [], []
    for m in measure_library():
        if m["name"] not in names or m["sector"] not in ("*", sector):
            continue
        base = (last[m["scope"]] if m["scope"] in ("s1", "s2")
                else sum(last["s3"].get(c, 0.0) for c in m["categories"]))
        share = m["share"]
        done, why = _lever_share(rec, m["lever_key"])
        if done is not None:
            share *= max(0.0, 1 - done)
            notes.append(f"{m['name']}: potential reduced by {why}")
        ab = round(base * share, -2)
        if ab <= 0:
            continue
        row = {"name": m["name"], "scope": m["scope"], "start_year": ly + 1 + m["start_offset"],
               "ramp_years": m["ramp_years"], "abatement_t": ab,
               "tiers": [{"share": 0.5, "cost_eur_per_t": m["cost_low"]},
                         {"share": 0.5, "cost_eur_per_t": m["cost_high"]}]}
        if m["scope"] == "s3":
            cats = [c for c in m["categories"] if last["s3"].get(c, 0) > 0]
            if not cats:
                continue
            row["categories"] = cats
        out.append(row)
    return out, notes


# ---- case -------------------------------------------------------------------------------------

def build_case(rec: dict, ev: list[dict], vals: dict, mode: str = "trend", budget_factor: float = 1.0,
               name: str = "Company") -> tuple[dict, list[str]]:
    """Case dictionary for ``inputs.company_from_dict`` plus notes on every fill."""
    hist, notes = history(rec, vals.get("s2_basis", "location"))
    if len(hist) < 1:
        raise ValueError("no year with both scope 1 and scope 2; the optimiser needs history")
    _, prof = _latest_profile(rec)
    nz_targets = [t["target_year"] for t in rec["targets"] if t["net_zero"]]
    nz_year = int(vals.get("net_zero_year") or (max(nz_targets) if nz_targets else 2050))
    fc, fnotes = forecast(hist, mode, vals, ev, nz_year)
    notes += fnotes
    turnover = vals.get("turnover_eur")
    if turnover is None:
        rev = prof.get("revenue") or {}
        turnover = to_eur(rev.get("value"), rev.get("unit", ""))[0]
    fte = vals.get("fte")
    if fte is None and prof.get("employees"):
        fte = to_count(prof["employees"].get("value"), prof["employees"].get("unit", ""))
    sector = vals["sector"]
    from decarbtarget import data_lib  # optimiser sector catalogue
    info = data_lib.sectors().get(sector)
    if info is None:
        notes.append(f"sector {sector!r} unknown to the optimiser; cross_sector used")
        sector = "cross_sector"
    elif info.get("sda_mandatory"):
        notes.append(f"sector {sector!r} needs SDA production data, which reports do not give in a fixed "
                     "form; cross_sector used for the ladder (ASSUMPTION)")
        sector = "cross_sector"
    va_ratio, growth = vals["value_added_ratio"], vals["growth"]
    rev_by_year = {}
    for y, p in rec["profiles"].items():
        r = p.get("revenue") or {}
        e, _ = to_eur(r.get("value"), r.get("unit", ""))
        if e:
            rev_by_year[int(y)] = e
    ly = max(hist)
    activity = {}
    for y in sorted(hist):
        src = rev_by_year.get(y) or (rev_by_year[min(rev_by_year, key=lambda x: abs(x - y))] if rev_by_year else turnover)
        if src:
            activity[y] = {"value_added_usd": src * va_ratio * EUR_USD}
    if ly in activity:
        for t in fc:
            activity[t] = {"value_added_usd": activity[ly]["value_added_usd"] * (1 + growth) ** (t - ly)}
    meas, mnotes = measures(rec, hist, vals.get("measures") or [], vals["sector"])
    notes += mnotes
    budget = vals.get("budget_eur")
    case = {
        "company": {"name": name, "sector": sector, "region": vals["region"],
                    "country_income": vals.get("country_income", "high"),
                    "turnover_eur": turnover, "fte": fte, "submission_year": int(vals["submission_year"]),
                    "net_zero_year": nz_year, "first_cycle": True},
        "emissions": {"history": hist, "forecast": fc},
        "activity": activity,
        "cost": {"discount_rate": vals["discount_rate"], "fallback_eur_per_t": vals["fallback_eur_per_t"]},
        "measures": meas,
    }
    if budget:
        case["cost"]["max_additional_eur"] = budget * budget_factor
    if vals.get("sales_regions"):
        case["company"]["sales_regions"] = vals["sales_regions"]
    return case, notes
