"""Sector classification: the model picks a key of ``data/sectors.yaml`` from the report's own
description of the business; the user approves it like any other assumption."""

from __future__ import annotations

import json
from typing import Literal

from pydantic import create_model

from decarbtarget import data_lib

SYSTEM = ("You map a company to one sector of the SBTi sector catalogue given. Base the choice only on the "
          "company's own description. Choose cross_sector if no sector-specific guidance clearly applies.")


def classify(llm, rec: dict) -> tuple[str, str]:
    """(sector key, basis). Without a model: cross_sector."""
    keys = sorted(data_lib.sectors())
    descs = {y: p.get("industry") for y, p in sorted(rec["profiles"].items())}
    if llm is None:
        return "cross_sector", "no model run; default"
    Choice = create_model("SectorChoice", sector=(Literal[tuple(keys)], ...), reason=(str, ...))
    res = llm.parse(step="classification", system=SYSTEM, schema=Choice,
                    content=[{"type": "text", "text": json.dumps({"sectors": keys, "industry_by_year": descs})}],
                    key_parts=["sector", descs])
    c = Choice.model_validate_json(res.text)
    latest = descs[max(descs)]
    return c.sector, f"model classification of the report's description '{latest}': {c.reason}"
