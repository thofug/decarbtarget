"""Step 7: human approval of the assumptions.

``out/<slug>/assumptions.yaml`` lists every input the reports do not disclose, with an id,
value, basis and status (pending, approved, edited, rejected). The user approves or edits them
in the file or with ``--interactive``. Edited values feed the adapter on the next run. The memo
is a draft until every assumption is approved or edited.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import yaml

STATUSES = ("pending", "approved", "edited", "rejected")
HEADER = ("# Assumptions for the target recommendation. Set status to approved, edit value (status: edited)\n"
          "# or reject. Rerun `decarbtarget agent` afterwards; edited values replace the proposals.\n")


def merge(proposed: list[dict], path: Path) -> list[dict]:
    """Keep the user's decisions from an existing file. A proposal whose value changed since the user
    approved it goes back to pending; an edited value stays."""
    if not Path(path).exists():
        return proposed
    old = {it["field"]: it for it in (yaml.safe_load(Path(path).read_text()) or [])}
    out = []
    for it in proposed:
        o = old.get(it["field"])
        if o is None:
            out.append(it)
        elif o.get("status") == "edited":
            out.append({**it, "value": o["value"], "status": "edited", "proposed": it["value"]})
        elif o.get("status") in ("approved", "rejected") and o.get("value") == it["value"]:
            out.append({**it, "status": o["status"]})
        else:
            out.append(it)
    return out


def save(items: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(HEADER + yaml.safe_dump(items, sort_keys=False, allow_unicode=True, width=110))


def load(path: Path) -> list[dict]:
    items = yaml.safe_load(Path(path).read_text()) or []
    for it in items:
        if it.get("status") not in STATUSES:
            raise ValueError(f"{it.get('id')}: status must be one of {STATUSES}")
    return items


def approved(items: list[dict]) -> bool:
    return all(it["status"] in ("approved", "edited") for it in items)


def pending(items: list[dict]) -> list[dict]:
    return [it for it in items if it["status"] not in ("approved", "edited")]


def interactive(items: list[dict], ask: Callable[[str], str] = input, say: Callable[[str], None] = print) -> list[dict]:
    """Walk through items that are not yet approved: [a]pprove, [e]dit, [r]eject, [s]kip, [A]pprove all."""
    rest_ok = False
    for it in items:
        if it["status"] in ("approved", "edited"):
            continue
        if rest_ok:
            it["status"] = "approved"
            continue
        say(f"\n{it['id']} {it['field']} = {it['value']!r} {it.get('unit', '')}\n   basis: {it['basis']}")
        while True:
            a = ask("   [a]pprove, [e]dit, [r]eject, [s]kip, [A]pprove all remaining: ").strip()
            if a in ("a", ""):
                it["status"] = "approved"
            elif a == "A":
                it["status"], rest_ok = "approved", True
            elif a == "r":
                it["status"] = "rejected"
            elif a == "s":
                pass
            elif a == "e":
                raw = ask("   new value (YAML): ")
                try:
                    it["proposed"], it["value"] = it["value"], yaml.safe_load(raw)
                except yaml.YAMLError as e:
                    say(f"   not valid YAML: {e}")
                    continue
                it["status"] = "edited"
            else:
                continue
            break
    return items
