"""Step 8: memo.md and result.json. Every number comes from Python data (ladder rows, evidence,
assumptions); the model contributes the choice and the wording of the claims, which passed the
number check in ``decision.py``."""

from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path

from .approval import approved, pending

DRAFT = "DRAFT – assumptions not approved"


def _bad(x) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def t(x) -> str:
    if _bad(x):
        return "–"
    x = float(x)
    return f"{x / 1e6:,.2f} Mt" if abs(x) >= 1e6 else f"{x / 1e3:,.0f} kt" if abs(x) >= 1e3 else f"{x:,.0f} t"


def eur(x) -> str:
    if _bad(x):
        return "–"
    x = float(x)
    return f"{x / 1e9:,.2f} bn €" if abs(x) >= 1e9 else f"{x / 1e6:,.0f} m €"


def pct(x, d: int = 1) -> str:
    return "–" if _bad(x) else f"{x * 100:.{d}f} %"


def temp(x) -> str:
    return "–" if _bad(x) else f"{x:.2f} °C"


def _claims(cl: list[dict]) -> list[str]:
    return [f"- {c['text']} ({', '.join(c['refs'])})" for c in cl] or ["- none"]


def evidence_lines(ev: list[dict]) -> list[str]:
    out = ["| Id | Series | Years | First | Last | Linear rate / yr | CAGR |", "|---|---|---|---|---|---|---|"]
    for e in ev:
        if e["kind"] == "realised_rate":
            out.append(f"| {e['id']} | {e['series']} | {e['first_year']}–{e['last_year']} | {t(e['first_value'])} | "
                       f"{t(e['last_value'])} | {pct(e['linear_rate'])} | {pct(e['cagr'])} |")
    out += ["", "| Id | Target | Base → target | Reduction | Achieved / required to date | On track | Rate needed from now |",
            "|---|---|---|---|---|---|---|"]
    for e in ev:
        if e["kind"] != "target_delivery":
            continue
        name = e["scope_coverage"] + (" (net zero)" if e["net_zero"] else "")
        red = "–" if e["reduction_pct"] is None else f"{e['reduction_pct']:g} %"
        if not e.get("assessed"):
            out.append(f"| {e['id']} | {name} | {e['base_year']} → {e['target_year']} | {red} | "
                       f"not assessed: {e.get('reason', '')} | | |")
            continue
        on = "–" if e["on_track_pct"] is None else f"{e['on_track_pct']:.0f} %"
        out.append(f"| {e['id']} | {name} | {e['base_year']} → {e['target_year']} | {red} | "
                   f"{pct(e['achieved_to_date'])} / {pct(e['required_to_date'])} | {on} | "
                   f"{pct(e['required_rate_from_now'])} |")
    for e in ev:
        if e["kind"] in ("lever", "capex", "intensity"):
            pts = "; ".join(f"FY{r['fiscal_year']} {r['value']:g} {r['unit']} (p. {r['page']})" for r in e["series"])
            out.append(f"- {e['id']} {e['kind']} *{e['name']}*: {pts}")
    dq = next((e for e in ev if e["kind"] == "data_quality"), None)
    if dq:
        out.append(f"- {dq['id']} data quality: {dq['errors']} errors, {dq['warnings']} warnings, {dq['gaps']} gaps, "
                   f"{dq['unlabelled_candidates']} unlabelled discontinuities, {dq['structural_events']} structural events")
    return out


def ladder_lines(run: dict) -> list[str]:
    out = [f"Run {run['id']}: {run['forecast']} forecast, budget {run['budget_factor']:g}x = "
           f"{eur(run['cost_limit_eur'])} (cost horizon {run['cost_horizon']}). Realised rate S1+2 (location) "
           f"{pct(run['realised_rate_s12_location'])} a year, S3 {pct(run['realised_rate_s3'])} a year.", "",
           "| Row | Option | Target year | S1+2 target | S3 target | Required rate S1+2 / S3 | Cost | Temp. | Within limit |",
           "|---|---|---|---|---|---|---|---|---|"]
    for r in run["rows"]:
        mark = " **pick**" if r["id"] == run["pick"] else ""
        out.append(f"| {r['id']}{mark} | {r['label']} | {r['target_year']} | {t(r['s12_target_t'])} | "
                   f"{t(r['s3_target_t'])} | {pct(r['required_rate_s12'])} / {pct(r['required_rate_s3'])} | "
                   f"{eur(r['cost_eur'])} | {temp(r['implied_temp_c'])} | {'yes' if r['within_limit'] else 'no'} |")
    return out


def variants_lines(runs: dict[str, dict], box) -> list[str]:
    out = ["| Run | Forecast | Budget | Optimiser pick | Cost | Temp. |", "|---|---|---|---|---|---|"]
    for rid, r in runs.items():
        p = box.lookup(r["pick"]) if r["pick"] else None
        out.append(f"| {rid} | {r['forecast']} | {r['budget_factor']:g}x ({eur(r['cost_limit_eur'])}) | "
                   f"{p['label'] if p else 'none within limit'} | {eur(p['cost_eur']) if p else '–'} | "
                   f"{temp(p['implied_temp_c']) if p else '–'} |")
    return out


def citation_lines(rec: dict) -> list[str]:
    out = ["| Field | FY | Value | Source report | Page | Quote | Quote found |", "|---|---|---|---|---|---|---|"]
    for name in ("scope1", "scope2_location", "scope2_market", "scope3_total"):
        for fy, s in sorted(rec["series"].get(name, {}).items()):
            c = s["citation"] or {}
            q = (c.get("quote") or "").replace("|", "/")[:80]
            out.append(f"| {name} | {fy} | {t(s['value'])} | FY{s['source_year']} | {c.get('page', '–')} | {q} | "
                       f"{'yes' if c.get('quote_found') else 'no'} |")
    return out


def write(out_dir: Path, *, name: str, rec: dict, ev: list[dict], items: list[dict], box, decision: dict,
          flags: list[str], usage: dict, tool_log: list | None = None) -> dict:
    """Write memo.md and result.json; returns the result dict."""
    runs = box.runs
    is_ok = approved(items)
    row = box.lookup(decision["recommended_row"]) if decision.get("recommended_row") else None
    run = runs.get(decision.get("recommended_run"))
    opt_pick = box.lookup(run["pick"]) if run and run["pick"] else None
    deviates = bool(row and opt_pick and row["id"] != opt_pick["id"])
    result = {
        "company": name, "status": "final" if is_ok else "draft", "created": dt.date.today().isoformat(),
        "years": rec["years"], "decision": decision, "recommended": row, "optimiser_pick": opt_pick,
        "deviates_from_optimiser": deviates, "runs": runs, "evidence": ev, "assumptions": items,
        "flags": flags, "issues": rec["issues"], "candidates": rec["candidates"],
        "structural_events": rec["structural_events"], "sources": rec["sources"], "usage": usage,
        "tool_log": tool_log or [], "adapter_notes": box.notes,
    }
    L = []
    if not is_ok:
        L += [f"> **{DRAFT}.** {len(pending(items))} of {len(items)} assumptions are not approved; see "
              "`assumptions.yaml` or rerun with `--interactive`.", ""]
    L += [f"# Target recommendation: {name}", "",
          f"Reports FY{rec['years'][0]}–FY{rec['years'][-1]}. Generated {result['created']} by `decarbtarget agent`.",
          ""]
    L += ["## Recommendation", ""]
    if row:
        L += [f"**{row['label']}** ({row['id']}; {run['forecast']} forecast, budget {run['budget_factor']:g}x).", "",
              f"- Target year {row['target_year']}: scope 1+2 {t(row['s12_target_t'])}, scope 3 {t(row['s3_target_t'])}",
              f"- Additional cost to the cost horizon: {eur(row['cost_eur'])} (limit {eur(run['cost_limit_eur'])}); "
              f"share priced at the fallback rate {pct(row['fallback_share'], 0)}",
              f"- Implied temperature: {temp(row['implied_temp_c'])} ({row['temp_basis']})",
              f"- Required reduction rate: S1+2 {pct(row['required_rate_s12'])} a year, S3 "
              f"{pct(row['required_rate_s3'])} a year; realised: S1+2 {pct(run['realised_rate_s12_location'])}, "
              f"S3 {pct(run['realised_rate_s3'])}"]
        if deviates:
            L.append(f"- The decision agent deviates from the optimiser's pick for this run, "
                     f"**{opt_pick['label']}** ({opt_pick['id']}).")
    else:
        L.append("No target option fits the cost limit in the recommended run.")
    L += ["", f"Source of the choice: {decision.get('source', 'decision agent (claims checked against tool results)')}.",
          ""]
    if decision.get("rationale"):
        L += ["## Why", ""] + _claims(decision["rationale"]) + [""]
        L += [f"## Credibility: {decision['credibility']}", ""] + _claims(decision["credibility_claims"]) + [""]
        L += ["## What must change", ""] + _claims(decision["what_must_change"]) + [""]
        if decision.get("assumption_dependencies"):
            L += ["Depends most on: " + ", ".join(decision["assumption_dependencies"]), ""]
    L += ["## Variants", ""] + variants_lines(runs, box) + [""]
    if run:
        L += ["## Target ladder (recommended run)", ""] + ladder_lines(run) + [""]
    L += ["## Track record", ""] + evidence_lines(ev) + [""]
    L += ["## Disclosed and assumed", "",
          "Disclosed: emissions by scope and category, targets, levers and capex with the citations below. "
          "Assumed: everything in this table.", "",
          "| Id | Input | Value | Basis | Status |", "|---|---|---|---|---|"]
    for it in items:
        v = json.dumps(it["value"], ensure_ascii=False) if not isinstance(it["value"], str) else it["value"]
        L.append(f"| {it['id']} | {it['field']} | {v[:80]} {it.get('unit', '')} | {it['basis']} | {it['status']} |")
    notes = sorted({n for ns in box.notes.values() for n in ns})
    if notes:
        L += ["", "Adapter notes:", ""] + [f"- {n}" for n in notes]
    L += ["", "## Data quality", ""]
    iss = [i for i in rec["issues"] if i["severity"] != "info"]
    L += [f"- FY{i['fiscal_year']} {i['field']}: {i['severity']} ({i['check']}): {i['message']}" for i in iss] or ["- no errors or warnings"]
    for c in rec["candidates"]:
        if c["kind"] == "note":
            continue
        lab = c["label"]
        L.append(f"- {c['id']} {c['kind']} {c['field']} FY{c['fiscal_year']}: {lab['label']}"
                 + (f" – {lab['explanation']}" if lab.get("explanation") else ""))
    L += [f"- flag: {f}" for f in flags]
    L += ["", "## Citations", ""] + citation_lines(rec)
    L += ["", "## Sources", ""] + [f"- FY{fy}: {s['url']} (sha256 {s['sha256'][:12]})" for fy, s in sorted(rec["sources"].items())]
    L += ["", "## Usage", "",
          f"{usage.get('calls', 0)} model calls ({usage.get('cached_calls', 0)} from cache), "
          f"{usage.get('input_tokens', 0):,} input and {usage.get('output_tokens', 0):,} output tokens, "
          f"{usage.get('cost_usd', 0):.2f} USD.", ""]
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "memo.md").write_text("\n".join(L))
    (out_dir / "result.json").write_text(json.dumps(result, indent=1, default=str))
    return result
