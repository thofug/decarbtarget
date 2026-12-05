"""Access to the shared input library in ``decarbtarget/data``."""

from __future__ import annotations

from functools import lru_cache
from importlib import resources

import pandas as pd
import yaml

RULEBOOKS = {"v1.3.1": "rulebook_v1_3_1.yaml", "v2.0": "rulebook_v2_0.yaml"}


def _path(name: str):
    return resources.files("decarbtarget") / "data" / name


@lru_cache(maxsize=None)
def rulebook(rid: str) -> dict:
    if rid not in RULEBOOKS:
        raise ValueError(f"unknown rulebook {rid!r}; choose one of {sorted(RULEBOOKS)}")
    with _path(RULEBOOKS[rid]).open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


@lru_cache(maxsize=None)
def sectors() -> dict:
    with _path("sectors.yaml").open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


@lru_cache(maxsize=None)
def table(name: str) -> pd.DataFrame:
    """Read a CSV from the data folder; lines starting with '#' are comments."""
    with _path(name).open(encoding="utf-8") as fh:
        return pd.read_csv(fh, comment="#")


def sda_pathway(key: str) -> pd.Series | None:
    df = table("sda_pathways.csv")
    sub = df[df["sector"] == key]
    if sub.empty:
        return None
    s = sub.set_index("year")["intensity"].astype(float)
    s.attrs["unit"] = sub["unit"].iloc[0]
    return s
