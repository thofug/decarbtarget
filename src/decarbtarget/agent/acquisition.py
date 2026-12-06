"""Step 1: get the last five sustainability reports and record where they came from.

Three ways in, in this order:

1. Uploaded files: a PDF already at ``data/reports/<slug>/<FY>.pdf`` (or copied there from
   ``--pdf-dir``) is registered as source ``local``.
2. ``companies.local.yaml`` lists report URLs or local paths per fiscal year.
3. Fallback: the web search tool looks for the PDF on the company's own domain.

Every file is checked (PDF header, domain for web finds) and recorded in
``data/reports/<slug>/manifest.json``.
Company names stay in git-ignored files (``companies.local.yaml``, ``data/``).
"""

from __future__ import annotations

import datetime as dt
import json
import re
import shutil
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import pdf

USER_AGENT = "decarbtarget/0.1 (report downloader)"
MIN_YEARS = 3


@dataclass
class CompanyConfig:
    name: str
    slug: str
    domain: str = ""
    reports: dict[int, str] = field(default_factory=dict)


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def load_companies(path: Path = Path("companies.local.yaml")) -> dict[str, CompanyConfig]:
    """Companies by lower-case name and by slug."""
    if not Path(path).exists():
        return {}
    raw = yaml.safe_load(Path(path).read_text()) or {}
    out = {}
    for c in raw.get("companies", []):
        cfg = CompanyConfig(name=c["name"], slug=c.get("slug") or slugify(c["name"]), domain=c.get("domain", ""),
                            reports={int(k): v for k, v in (c.get("reports") or {}).items()})
        out[cfg.name.lower()] = out[cfg.slug] = cfg
    return out


def default_years(n: int = 5, today: dt.date | None = None) -> list[int]:
    """Last ``n`` fiscal years with a published report: reports for FY t appear in spring t+1."""
    today = today or dt.date.today()
    last = today.year - 1 if today.month >= 5 else today.year - 2
    return list(range(last - n + 1, last + 1))


def _on_domain(url: str, domain: str) -> bool:
    if not domain:
        return True
    host = urllib.parse.urlparse(url).hostname or ""
    return host == domain or host.endswith("." + domain)


def _is_local(ref: str) -> bool:
    return "://" not in ref


def fetch(ref: str, dest: Path, timeout: int = 120) -> None:
    """Copy a local path or download a URL to ``dest``; refuse anything that is not a PDF."""
    if _is_local(ref):
        data = Path(ref).expanduser().read_bytes()
        if not data.startswith(b"%PDF"):
            raise ValueError(f"not a PDF: {ref}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return
    download(ref, dest, timeout)


def years_in_name(name: str) -> list[int]:
    return [int(y) for y in re.findall(r"(?<!\d)(20\d\d)(?!\d)", name)]


def import_pdfs(pdf_dir: Path, slug: str, years: list[int], data_dir: Path = Path("data")) -> dict[int, Path]:
    """Copy uploaded PDFs into ``data/reports/<slug>/<FY>.pdf``.

    A file counts for fiscal year FY if its name is ``<FY>.pdf`` or holds FY as the only year
    (``sustainability-report-2024.pdf``). Names with two years (``2024-2025``) are skipped: the
    fiscal year is ambiguous, so rename such files to ``<FY>.pdf``."""
    folder = data_dir / "reports" / slug
    found: dict[int, Path] = {}
    for f in sorted(Path(pdf_dir).glob("*.pdf")) + sorted(Path(pdf_dir).glob("*.PDF")):
        ys = years_in_name(f.stem)
        fy = int(f.stem) if f.stem.isdigit() else (ys[0] if len(ys) == 1 else None)
        if fy in years and fy not in found:
            if f.read_bytes()[:4] != b"%PDF":
                continue
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, folder / f"{fy}.pdf")
            found[fy] = f
    return found


def download(url: str, dest: Path, timeout: int = 120) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
    if not data.startswith(b"%PDF"):
        raise ValueError(f"not a PDF: {url}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)


def _entry(dest: Path, url: str, source: str) -> dict:
    return {"status": "ok", "url": url, "source": source, "file": dest.name,
            "retrieved": dt.date.today().isoformat(), "sha256": pdf.sha256(dest),
            "pages": pdf.page_count(dest), "bytes": dest.stat().st_size}


def acquire(cfg: CompanyConfig, years: list[int], data_dir: Path = Path("data"), llm=None,
            min_years: int | None = None) -> dict:
    """Download (or reuse) each year's report; returns and writes the manifest."""
    folder = data_dir / "reports" / cfg.slug
    mpath = folder / "manifest.json"
    manifest = json.loads(mpath.read_text()) if mpath.exists() else {"company_slug": cfg.slug, "years": {}}
    for fy in years:
        dest = folder / f"{fy}.pdf"
        entry = manifest["years"].get(str(fy))
        if dest.exists() and entry and entry.get("sha256") == pdf.sha256(dest):
            continue
        if dest.exists() and (not entry or entry.get("source") == "local" or entry.get("status") != "ok"):
            if dest.read_bytes()[:4] != b"%PDF":
                manifest["years"][str(fy)] = {"status": "missing", "reason": f"{dest.name} is not a PDF"}
                continue
            manifest["years"][str(fy)] = _entry(dest, url="local upload", source="local")
            continue
        url, source = cfg.reports.get(fy), "config"
        if not url and llm is not None and cfg.domain:
            from .llm import find_report_url
            link = find_report_url(llm, cfg.name, cfg.domain, fy)
            url, source = (link.url, "web_search") if link and link.fiscal_year == fy else (None, None)
        if not url:
            manifest["years"][str(fy)] = {"status": "missing", "reason": "no URL configured or found"}
            continue
        if source == "web_search" and not _on_domain(url, cfg.domain):
            manifest["years"][str(fy)] = {"status": "missing", "reason": f"found URL off domain: {url}"}
            continue
        if source == "config" and _is_local(url):
            source = "local"
        try:
            fetch(url, dest)
        except Exception as e:  # noqa: BLE001 - record and continue with the other years
            manifest["years"][str(fy)] = {"status": "missing", "reason": f"download failed: {e}", "url": url}
            continue
        manifest["years"][str(fy)] = _entry(dest, url=url, source=source)
    ok = [y for y, e in manifest["years"].items() if e.get("status") == "ok" and int(y) in years]
    manifest["gaps"] = sorted(set(map(str, years)) - set(ok))
    folder.mkdir(parents=True, exist_ok=True)
    mpath.write_text(json.dumps(manifest, indent=1, sort_keys=True))
    need = MIN_YEARS if min_years is None else min_years
    if len(ok) < need:
        raise RuntimeError(f"only {len(ok)} of {len(years)} reports available for {cfg.slug} "
                           f"(need {need}); gaps: {manifest['gaps']}")
    return manifest
