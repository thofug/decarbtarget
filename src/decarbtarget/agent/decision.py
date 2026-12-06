"""Step 6: the decision agent.

The model gets three tools and no other numbers:

- ``run_ladder(forecast, budget_factor)`` runs the optimiser (``ladder.build_ladder`` and
  ``ladder.recommend``) on the trend or stated forecast at 0.5x, 1x or 2x the cost limit;
  runs have fixed ids R1 to R6, rows ``R<n>.<k>``,
- ``get_evidence()`` returns the track record E1, E2, ...,
- ``get_assumptions()`` returns the assumption list A1, A2, ...

It answers with a structured ``Decision``: which run and row it recommends and why, each claim
with references. Figures go into claims as placeholders such as ``{R1.3.cost_eur}``, which
Python fills in from the tool result, so the model never types a figure. A number it types
anyway must occur in the data the claim references (to the precision written); a claim that
fails is sent back once, then dropped. The memo takes every number from Python.
"""

from __future__ import annotations

import json
import math
import re
from typing import Literal

from pydantic import BaseModel, Field

from decarbtarget import inputs, ladder

from . import adapter
from .llm import ChatLLM
from .memo import eur, pct, t, temp

RUNS = {"R1": ("trend", 1.0), "R2": ("trend", 0.5), "R3": ("trend", 2.0),
        "R4": ("stated", 1.0), "R5": ("stated", 0.5), "R6": ("stated", 2.0)}
MAX_TURNS = 12

SYSTEM = """You advise a company's board on which emission reduction target to commit to.
You work only with the tools: run_ladder runs the decarbtarget optimiser, get_evidence gives the company's track record from its reports, get_assumptions lists every input that is not disclosed.

How to decide:
- The optimiser ranks target options from the highest ambition down and picks the first one within the cost limit. Your job is to judge that pick: is it credible given the track record, and how much does it depend on the forecast basis (trend = the company keeps its realised pace; stated = the company meets its own targets) and on the budget assumption?
- Compare the required annual reduction rate of the pick with the realised rate; both are given in the run results.
- Prefer the trend forecast unless the evidence shows the company delivering on its targets.

Rules:
- Write every figure as a placeholder {ID.field} that names a tool result and one of its fields, for example {R1.3.cost_eur}, {R1.3.required_rate_s12}, {R1.realised_rate_s12_location}, {E4.linear_rate}, {E9.on_track_pct}, {A11.value}. Python fills in the formatted value. Rates and shares are fractions in the tool results; Python shows them in percent. Negative rates mean falling emissions.
- Never compute, estimate or type a number yourself, except years. A typed number must appear in the referenced tool results.
- Every claim lists the ids of the tool results it rests on (R<n>.<k>, R<n>, E<n>, A<n>).
- Name the assumptions the recommendation depends on most.
- Write plain English for a board member."""


class Claim(BaseModel):
    text: str
    refs: list[str] = Field(description="Ids of the tool results that support this claim, e.g. ['R1.3', 'E4'].")


class Decision(BaseModel):
    recommended_run: Literal["R1", "R2", "R3", "R4", "R5", "R6"]
    recommended_row: str = Field(description="Row id in that run, e.g. 'R1.3'.")
    rationale: list[Claim]
    credibility: Literal["high", "medium", "low"]
    credibility_claims: list[Claim]
    what_must_change: list[Claim] = Field(description="What the company must do differently to deliver the target.")
    assumption_dependencies: list[str] = Field(description="Ids of the assumptions the recommendation depends on most.")


TOOLS = [
    {"name": "run_ladder", "eager_input_streaming": True,
     "description": "Run the decarbtarget optimiser on one forecast and budget variant. Returns the run id, the "
                    "optimiser's pick, and every target option (row ids R<n>.<k>) with target values, gaps, cost, "
                    "implied temperature, whether it is within the cost limit, and the required versus realised "
                    "annual reduction rate.",
     "input_schema": {"type": "object", "additionalProperties": False,
                      "properties": {"forecast": {"type": "string", "enum": ["trend", "stated"]},
                                     "budget_factor": {"type": "number", "enum": [0.5, 1, 2]}},
                      "required": ["forecast", "budget_factor"]}},
    {"name": "get_evidence", "eager_input_streaming": True,
     "description": "The company's track record from its reports: realised rates per scope, delivery against "
                    "past targets, lever KPIs, climate capex, data quality. Ids E<n>.",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "get_assumptions", "eager_input_streaming": True,
     "description": "Every optimiser input that is not disclosed, with value, basis and approval status. Ids A<n>.",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
]


def _sig(x, n: int = 4):
    if isinstance(x, bool) or x is None:
        return x
    if isinstance(x, (int, float)):
        if not math.isfinite(x):
            return None
        if x == 0:
            return 0
        v = round(x, -int(math.floor(math.log10(abs(x)))) + n - 1)
        return int(v) if float(v).is_integer() else v
    return x


class Toolbox:
    """Runs the optimiser for the decision agent and keeps every result by id."""

    def __init__(self, rec: dict, ev: list[dict], items: list[dict], name: str = "Company"):
        self.rec, self.ev, self.items, self.name = rec, ev, items, name
        self.vals = adapter.values(items)
        self.runs: dict[str, dict] = {}
        self.notes: dict[str, list[str]] = {}

    def realised(self, key: str) -> float | None:
        e = next((e for e in self.ev if e["kind"] == "realised_rate" and e["series"] == key), None)
        return None if e is None else -e["linear_rate"]

    def run(self, rid: str) -> dict:
        if rid in self.runs:
            return self.runs[rid]
        mode, factor = RUNS[rid]
        case, notes = adapter.build_case(self.rec, self.ev, self.vals, mode, factor, self.name)
        c = inputs.company_from_dict(case)
        lad = ladder.build_ladder(c)
        rec = ladder.recommend(c, lad)
        e = c.emissions()
        ly = c.last_actual_year
        s12_last = float(e.loc[ly, ["s1", "s2"]].sum())
        cats = c.s3_cols_present()
        s3_last = float(e.loc[ly, cats].sum()) if cats else 0.0
        rows = []
        for k, (_, r) in enumerate(lad.iterrows(), 1):
            n = int(r["target_year"]) - ly
            req12 = (s12_last - r["s12_target"]) / s12_last / n if n > 0 and s12_last else None
            req3 = ((s3_last - r["s3_target"]) / s3_last / n
                    if n > 0 and s3_last and r["s3_target"] is not None and not _nan(r["s3_target"]) else None)
            rows.append({"id": f"{rid}.{k}", "family": r["family"], "label": r["label"], "rulebook": r["rulebook"],
                         "base_year": int(r["base_year"]), "target_year": int(r["target_year"]),
                         "net_zero_year": _int(r["net_zero_year"]),
                         "s12_target_t": _sig(r["s12_target"]), "s3_target_t": _sig(_num(r["s3_target"])),
                         "gap_s12_t": _sig(r["gap_s12"]), "gap_s3_t": _sig(_num(r["gap_s3"])),
                         "cost_eur": _sig(r["cost_eur"]), "fallback_share": _sig(_num(r["fallback_share"])),
                         "implied_temp_c": _sig(_num(r["implied_temp"]), 3), "temp_basis": r["temp_basis"],
                         "within_limit": bool(r["within_limit"]),
                         "required_rate_s12": _sig(req12, 3), "required_rate_s3": _sig(req3, 3),
                         "measures": r["measures"]})
        pick = rec["pick"]
        pick_id = None
        if pick is not None:
            pick_id = next(row["id"] for row, (_, r) in zip(rows, lad.iterrows()) if r["label"] == pick["label"])
        out = {"id": rid, "forecast": mode, "budget_factor": factor,
               "cost_limit_eur": _sig(c.max_additional_cost_eur), "cost_horizon": lad.attrs.get("horizon"),
               "last_actual_year": ly, "pick": pick_id, "redirected": bool(rec["redirected"]),
               "sbti_reachable": bool(rec["sbti_reachable"]), "plan_temp_c": _sig(rec["plan_temp"], 3),
               "realised_rate_s12_location": _sig(self.realised("s12_location"), 3),
               "realised_rate_s3": _sig(self.realised("s3"), 3), "rows": rows}
        self.runs[rid] = out
        self.notes[rid] = notes
        return out

    def all_runs(self) -> dict[str, dict]:
        return {rid: self.run(rid) for rid in RUNS}

    def call(self, name: str, args: dict) -> dict:
        if name == "run_ladder":
            f, b = args.get("forecast"), float(args.get("budget_factor", 0))
            rid = next((k for k, v in RUNS.items() if v == (f, b)), None)
            if rid is None:
                raise ValueError(f"no run for forecast={f!r}, budget_factor={b!r}")
            return self.run(rid)
        if name == "get_evidence":
            return {"evidence": [_compact(e) for e in self.ev]}
        if name == "get_assumptions":
            return {"assumptions": self.items}
        raise ValueError(f"unknown tool {name}")

    def lookup(self, ref: str):
        """The data behind an id, or None."""
        if ref in self.runs:
            r = self.runs[ref]
            return {k: v for k, v in r.items() if k != "rows"}
        m = re.fullmatch(r"(R\d)\.(\d+)", ref)
        if m and m.group(1) in self.runs:
            k = int(m.group(2))
            rows = self.runs[m.group(1)]["rows"]
            if 1 <= k <= len(rows):
                return {**rows[k - 1], "run": {kk: v for kk, v in self.runs[m.group(1)].items() if kk != "rows"}}
        for e in self.ev:
            if e["id"] == ref:
                return e
        for a in self.items:
            if a["id"] == ref:
                return a
        return None


def _nan(x) -> bool:
    return isinstance(x, float) and math.isnan(x)


def _num(x):
    return None if x is None or _nan(x) else float(x)


def _int(x):
    return None if x is None or _nan(x) else int(x)


def _compact(e: dict) -> dict:
    out = {}
    for k, v in e.items():
        if k == "citations":
            out[k] = [{"source_year": c.get("source_year"), "page": c.get("page")} for c in v]
        elif isinstance(v, float):
            out[k] = _sig(v)
        else:
            out[k] = v
    return out


# ---- number check -----------------------------------------------------------------------------

_SCALE = {"bn": 1e9, "billion": 1e9, "mn": 1e6, "million": 1e6, "m": 1e6, "mt": 1e6, "k": 1e3, "kt": 1e3,
          "thousand": 1e3}
_PCT = ("%", "percent", "per cent")
_NUM = re.compile(r"(?<![\w.])[-+−]?(\d[\d,]*(?:\.\d+)?)\s*(%|per ?cent|bn|billion|mn|million|mt|kt|m|k|thousand)?(?![\w])",
                  re.IGNORECASE)
_PH = re.compile(r"\{(R\d(?:\.\d+)?|E\d+|A\d+)\.([A-Za-z0-9_]+)\}")
_FRACTIONS = {"cagr", "fallback_share", "achieved_to_date", "required_to_date", "share"}


def fmt_value(key: str, v) -> str:
    """Display form of one tool-result field, so placeholders read like the memo tables."""
    if v is None:
        return "n/a"
    if isinstance(v, str):
        return v
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False)
    if key.endswith("_t") or key in ("first_value", "last_value", "base_value", "target_value"):
        return t(v)
    if "eur" in key:
        return eur(v)
    if "temp" in key:
        return temp(v)
    if key == "on_track_pct":
        return f"{v:.0f} %"
    if key == "reduction_pct":
        return f"{v:g} %"
    if "rate" in key or key in _FRACTIONS:
        return pct(v)
    if "year" in key or key == "cost_horizon":
        return str(int(v))
    if key == "budget_factor":
        return f"{v:g}x"
    return f"{v:g}"


def render(text: str, box: "Toolbox") -> tuple[str, list[str], list[str]]:
    """Fill placeholders {ID.field}; returns (text, errors, ids used)."""
    errs, ids = [], []

    def sub(m):
        rid, key = m.group(1), m.group(2)
        data = box.lookup(rid)
        if data is None or key not in data:
            errs.append(f"placeholder {m.group(0)}: " + ("unknown id" if data is None else f"no field '{key}'"))
            return m.group(0)
        ids.append(rid)
        return fmt_value(key, data[key])
    return _PH.sub(sub, text), errs, ids
_STRIP = [re.compile(r"\b[RAEC]\d+(?:\.\d+)?\b"),                                    # ids
          re.compile(r"(?i)\b(?:scopes?|s|cat(?:egory|egories)?)\s*\d+(?:\s*(?:\+|and|,|-)\s*\d+)*"),
          re.compile(r"(?i)\b(?:v|version)\s*\d+(?:\.\d+)*"), re.compile(r"(?i)\bC[1-8]\b")]


def numbers(text: str) -> list[tuple[float, int, float, bool]]:
    """(value as written, decimals, scale, is_percent) for every number in a claim."""
    s = _PH.sub(" ", text)
    for p in _STRIP:
        s = p.sub(" ", s)
    out = []
    for m in _NUM.finditer(s):
        raw, unit = m.group(1).replace(",", ""), (m.group(2) or "").lower()
        if not raw.replace(".", "").isdigit():
            continue
        d = len(raw.split(".")[1]) if "." in raw else 0
        out.append((float(raw), d, _SCALE.get(unit, 1.0), unit in _PCT))
    return out


def _values(o) -> list[float]:
    if isinstance(o, bool) or o is None:
        return []
    if isinstance(o, (int, float)):
        return [float(o)] if math.isfinite(o) else []
    if isinstance(o, str):
        return [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", o)
                if x.replace(",", "").replace(".", "").isdigit()]
    if isinstance(o, dict):
        return [v for x in o.values() for v in _values(x)]
    if isinstance(o, list):
        return [v for x in o for v in _values(x)]
    return []


def number_supported(n: tuple[float, int, float, bool], vals: list[float]) -> bool:
    b, d, scale, pct = n
    half = 0.5 * 10 ** (-d)
    for v in vals:
        v = abs(v)
        # the written unit decides the scale; a bare number must match a value as it stands
        cands = [v * 100, v] if pct else [v / scale]
        for c in cands:
            if abs(c - b) <= half + 1e-9 or (b and abs(c - b) / b <= 0.005):
                return True
    return False


def check_claims(claims: list[Claim], box: Toolbox) -> list[str]:
    errs = []
    for i, c in enumerate(claims):
        _, perrs, _ = render(c.text, box)
        errs += [f"claim {i + 1} ('{c.text[:60]}'): {e}" for e in perrs]
        data = [box.lookup(r) for r in c.refs]
        missing = [r for r, d in zip(c.refs, data) if d is None]
        if missing:
            errs.append(f"claim {i + 1} ('{c.text[:60]}'): unknown refs {missing}")
            continue
        vals = _values(data)
        bad = [n for n in numbers(c.text) if not number_supported(n, vals)]
        if bad:
            shown = ", ".join(f"{b[0]:g}{'%' if b[3] else ''}" for b in bad)
            errs.append(f"claim {i + 1} ('{c.text[:60]}'): numbers {shown} not in refs {c.refs}")
    return errs


def _all_claims(d: Decision) -> list[Claim]:
    return d.rationale + d.credibility_claims + d.what_must_change


def check_decision(d: Decision, box: Toolbox) -> list[str]:
    errs = []
    if d.recommended_run not in box.runs:
        errs.append(f"run {d.recommended_run} was never run; call run_ladder first")
    elif box.lookup(d.recommended_row) is None or not d.recommended_row.startswith(d.recommended_run + "."):
        errs.append(f"row {d.recommended_row} is not a row of {d.recommended_run}")
    unknown = [a for a in d.assumption_dependencies if box.lookup(a) is None]
    if unknown:
        errs.append(f"unknown assumption ids {unknown}")
    return errs + check_claims(_all_claims(d), box)


# ---- loop -------------------------------------------------------------------------------------

def decide(llm: ChatLLM, box: Toolbox, log: list | None = None) -> tuple[Decision | None, list[str]]:
    """Run the tool loop; returns the checked decision and flags."""
    messages: list[dict] = [{"role": "user", "content": "Recommend the target the company should commit to. "
                             "Start by running the ladder on the trend forecast at budget factor 1."}]
    flags: list[str] = []
    retried = False
    for _ in range(MAX_TURNS):
        res = llm.chat(step="decision", system=SYSTEM, messages=messages, tools=TOOLS, schema=Decision)
        messages.append({"role": "assistant", "content": res.content})
        if res.stop_reason == "tool_use":
            results = []
            for tu in res.tool_uses():
                try:
                    out, err = box.call(tu["name"], tu.get("input") or {}), False
                except Exception as e:  # noqa: BLE001 - report to the model, it can correct the call
                    out, err = {"error": str(e)}, True
                if log is not None:
                    log.append({"tool": tu["name"], "input": tu.get("input"), "error": err})
                results.append({"type": "tool_result", "tool_use_id": tu["id"], "is_error": err,
                                "content": json.dumps(out, default=str)})
            messages.append({"role": "user", "content": results})
            continue
        if res.stop_reason == "pause_turn":
            continue
        try:
            d = Decision.model_validate_json(res.text)
        except ValueError as e:
            if retried:
                return None, flags + [f"decision not parseable: {e}"]
            retried = True
            messages.append({"role": "user", "content": f"Your answer did not match the schema: {e}. Answer again."})
            continue
        errs = check_decision(d, box)
        if not errs:
            return d, flags
        if retried:
            return _drop_failed(d, box, flags + errs)
        retried = True
        messages.append({"role": "user", "content": "These parts of your answer fail the checks:\n- "
                         + "\n- ".join(errs) + "\nUse only numbers from the referenced tool results, or call the "
                         "tools again. Answer again."})
    return None, flags + [f"no decision after {MAX_TURNS} turns"]


def _drop_failed(d: Decision, box: Toolbox, flags: list[str]) -> tuple[Decision | None, list[str]]:
    if any(e.startswith(("run ", "row ")) for e in check_decision(d, box)):
        return None, flags + ["decision rejected: recommended run or row invalid after retry"]
    keep = {}
    for name in ("rationale", "credibility_claims", "what_must_change"):
        cl = getattr(d, name)
        keep[name] = [c for c in cl if not check_claims([c], box)]
        dropped = len(cl) - len(keep[name])
        if dropped:
            flags.append(f"{dropped} {name.replace('_', ' ')} dropped: numbers not traceable to tool results")
    deps = [a for a in d.assumption_dependencies if box.lookup(a) is not None]
    return d.model_copy(update={**keep, "assumption_dependencies": deps}), flags


def render_decision(d: Decision, box: Toolbox) -> dict:
    """The decision as stored and shown: placeholders filled in, the template kept for the audit trail,
    placeholder ids added to the references."""
    out = d.model_dump()
    for name in ("rationale", "credibility_claims", "what_must_change"):
        for c in out[name]:
            text, _, ids = render(c["text"], box)
            c["template"], c["text"] = c["text"], text
            c["refs"] = list(dict.fromkeys(c["refs"] + ids))
    out["source"] = "decision agent (figures filled in by Python, typed numbers checked against tool results)"
    return out


def python_decision(box: Toolbox) -> dict:
    """Without a model: the optimiser's pick on the trend forecast at 1x budget."""
    r = box.run("R1")
    return {"recommended_run": "R1", "recommended_row": r["pick"], "rationale": [], "credibility": None,
            "credibility_claims": [], "what_must_change": [], "assumption_dependencies": [],
            "source": "optimiser only (no decision agent)"}
