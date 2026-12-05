"""PDF helpers: page text, section locator, page subsets, citation checks (all deterministic)."""

from __future__ import annotations

import hashlib
import io
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from pypdf import PdfReader, PdfWriter

# keywords that mark the pages the extraction needs (GRI and ESRS wording)
SECTION_KEYWORDS = [
    "scope 1", "scope 2", "scope 3", "ghg emissions", "greenhouse gas", "co2e", "co2 emissions",
    "e1-6", "e1-4", "e1-3", "e1-1", "transition plan", "climate target", "reduction target",
    "science based targets", "sbti", "net zero", "net-zero", "taxonomy", "capex",
    "location-based", "market-based", "restat", "recalculat", "base year",
]
MAX_PAGES = 550          # API limit is 600 pages per request; keep headroom
MAX_BYTES = 30_000_000   # request limit is 32 MB


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@lru_cache(maxsize=32)
def _reader(path: str) -> PdfReader:
    return PdfReader(path)


def page_count(path: Path) -> int:
    return len(_reader(str(path)).pages)


@lru_cache(maxsize=4096)
def page_text(path: str, page: int) -> str:
    """Text of a physical page (1-based)."""
    try:
        return _reader(path).pages[page - 1].extract_text() or ""
    except Exception:  # noqa: BLE001 - damaged page: treat as empty
        return ""


def page_label(path: Path, page: int) -> str | None:
    try:
        labels = _reader(str(path)).page_labels
        return labels[page - 1] if labels else None
    except Exception:  # noqa: BLE001
        return None


def normalise(text: str) -> str:
    """Lower case, unify dashes, subscripts and whitespace, join hyphenated line breaks."""
    t = unicodedata.normalize("NFKC", text).lower()
    t = t.replace("­", "").replace("₂", "2")
    t = re.sub(r"[‐-―−]", "-", t)
    t = re.sub(r"-\s*\n\s*", "", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def quote_on_page(path: Path, page: int, quote: str) -> bool:
    if page < 1 or page > page_count(path) or not quote.strip():
        return False
    hay, needle = normalise(page_text(str(path), page)), normalise(quote)
    if needle in hay:
        return True
    # tolerate lost spaces in table extraction
    return needle.replace(" ", "") in hay.replace(" ", "")


def number_variants(value: float) -> set[str]:
    """Printed forms of a number: 1234567.8 -> '1,234,567.8', '1.234.567,8', '1 234 567,8', ..."""
    out = set()
    for decimals in range(0, 4):
        s = f"{value:,.{decimals}f}"
        if decimals and float(s.replace(",", "")) != round(value, decimals):
            continue
        if abs(float(s.replace(",", "")) - value) > 1e-9 * max(1.0, abs(value)):
            continue
        out |= {s, s.replace(",", ""),
                s.replace(",", "X").replace(".", ",").replace("X", "."),
                s.replace(",", " "), s.replace(",", " "),
                s.replace(",", " ").replace(".", ",")}
    return {x.lower() for x in out}


def value_on_page(path: Path, page: int, value: float | None) -> bool | None:
    if value is None or page < 1 or page > page_count(path):
        return None
    hay = normalise(page_text(str(path), page))
    return any(v in hay for v in number_variants(value))


def relevant_pages(path: Path, keywords=SECTION_KEYWORDS, context: int = 1) -> list[int]:
    """Pages that mention any keyword, plus ``context`` pages either side, in order."""
    n = page_count(path)
    hit = {p for p in range(1, n + 1) if any(k in normalise(page_text(str(path), p)) for k in keywords)}
    pages = sorted({q for p in hit for q in range(p - context, p + context + 1) if 1 <= q <= n})
    return pages


def subset_pdf(path: Path, pages: list[int]) -> bytes:
    """A new PDF holding only ``pages`` (1-based, original order)."""
    r, w = _reader(str(path)), PdfWriter()
    for p in pages:
        w.add_page(r.pages[p - 1])
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def pages_to_send(path: Path) -> list[int]:
    """All pages if the report fits one request, else the keyword pages (capped)."""
    n = page_count(path)
    if n <= MAX_PAGES and Path(path).stat().st_size <= MAX_BYTES:
        return list(range(1, n + 1))
    pages = relevant_pages(path)
    return pages[:MAX_PAGES]
