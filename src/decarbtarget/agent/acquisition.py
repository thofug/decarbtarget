"""Step 1: get the last five sustainability reports and record where they came from.

Primary path: ``companies.local.yaml`` lists each company with optional report URLs per fiscal
year. Fallback: the web search tool looks for the PDF on the company's own domain. Every
download is checked (PDF header, domain) and recorded in ``data/reports/<slug>/manifest.json``.
Company names stay in git-ignored files (``companies.local.yaml``, ``data/``).
"""

from __future__ import annotations

import datetime as dt
import json
import re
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


def download(url: str, dest: Path, timeout: int = 120) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - URLs from config or checked domain
        data = r.read()
    if not data.startswith(b"%PDF"):
        raise ValueError(f"not a PDF: {url}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)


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
        try:
            download(url, dest)
        except Exception as e:  # noqa: BLE001 - record and continue with the other years
            manifest["years"][str(fy)] = {"status": "missing", "reason": f"download failed: {e}", "url": url}
            continue
        manifest["years"][str(fy)] = {
            "status": "ok", "url": url, "source": source, "file": dest.name,
            "retrieved": dt.date.today().isoformat(), "sha256": pdf.sha256(dest),
            "pages": pdf.page_count(dest), "bytes": dest.stat().st_size,
        }
    ok = [y for y, e in manifest["years"].items() if e.get("status") == "ok" and int(y) in years]
    manifest["gaps"] = sorted(set(map(str, years)) - set(ok))
    folder.mkdir(parents=True, exist_ok=True)
    mpath.write_text(json.dumps(manifest, indent=1, sort_keys=True))
    need = MIN_YEARS if min_years is None else min_years
    if len(ok) < need:
        raise RuntimeError(f"only {len(ok)} of {len(years)} reports available for {cfg.slug} "
                           f"(need {need}); gaps: {manifest['gaps']}")
    return manifest
