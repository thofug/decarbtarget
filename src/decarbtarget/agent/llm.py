"""Claude API access with an on-disk cache and a usage log.

Every response is cached under ``.cache/llm/`` by a hash of model, prompt, document and schema,
so an evaluation run repeats without new API calls. Every call, cached or not, is logged with
tokens and cost to ``usage.jsonl``.

Credentials: the zero-argument client reads ``ANTHROPIC_API_KEY`` (or an ``ant auth login``
profile). Never commit a key.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel

DEFAULT_MODEL = "claude-sonnet-5-5"   # extraction
STRONG_MODEL = "claude-opus-5-5"      # reconciliation and decision
FALLBACK_BETA = "server-side-fallback-2026-07-01"

# USD per million tokens: input, output, cache read (list prices, Nov 2026; VERIFY before quoting)
PRICES = {
    "claude-opus-5-5": (4.00, 20.00, 0.20),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
}
CACHE_WRITE_FACTOR = 1.25   # 5-minute cache write, relative to input price


def model_for(step: str) -> str:
    """Model per step: ``DECARB_MODEL`` for extraction, ``DECARB_STRONG_MODEL`` for the rest."""
    if step == "extraction":
        return os.environ.get("DECARB_MODEL", DEFAULT_MODEL)
    return os.environ.get("DECARB_STRONG_MODEL", STRONG_MODEL)


def cost_usd(model: str, usage: dict) -> float:
    p_in, p_out, p_read = PRICES.get(model, PRICES[DEFAULT_MODEL])
    return (usage.get("input_tokens", 0) * p_in
            + usage.get("cache_creation_input_tokens", 0) * p_in * CACHE_WRITE_FACTOR
            + usage.get("cache_read_input_tokens", 0) * p_read
            + usage.get("output_tokens", 0) * p_out) / 1e6


@dataclass
class ParseResult:
    text: str                 # raw JSON text the model returned
    usage: dict
    model: str
    cached: bool
    stop_reason: str | None = None


@dataclass
class ChatResult:
    content: list[dict]       # assistant content blocks as plain dicts (sent back unchanged)
    stop_reason: str | None
    usage: dict
    model: str
    cached: bool

    @property
    def text(self) -> str:
        return "".join(b.get("text", "") for b in self.content if b.get("type") == "text")

    def tool_uses(self) -> list[dict]:
        return [b for b in self.content if b.get("type") == "tool_use"]


class LLM(Protocol):
    def parse(self, *, step: str, system: str, content: list[dict], schema: type[BaseModel],
              key_parts: list[str], max_tokens: int = 64000) -> ParseResult: ...

    def upload(self, data: bytes, name: str, sha: str) -> str: ...


class ChatLLM(Protocol):
    def chat(self, *, step: str, system: str, messages: list[dict], tools: list[dict],
             schema: type[BaseModel], max_tokens: int = 32000) -> ChatResult: ...


def _key(*parts: Any) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(json.dumps(p, sort_keys=True, default=str).encode())
    return h.hexdigest()


@dataclass
class ClaudeLLM:
    """Real client. ``cache_dir`` holds responses and file ids; ``usage_log`` gets one line per call."""
    cache_dir: Path = Path(".cache")
    usage_log: Path | None = None
    offline: bool = False                 # True: only cached responses, never call the API
    _client: Any = field(default=None, repr=False)

    def client(self):
        if self._client is None:
            import anthropic
            self._client = anthropic.Anthropic()
        return self._client

    # -- files ---------------------------------------------------------------------------------
    def upload(self, data: bytes, name: str, sha: str) -> str:
        index = self.cache_dir / "files.json"
        ids = json.loads(index.read_text()) if index.exists() else {}
        if sha in ids:
            return ids[sha]
        if self.offline:
            raise RuntimeError(f"offline mode: {name} was never uploaded")
        f = self.client().files.upload(file=(name, data, "application/pdf"))
        ids[sha] = f.id
        index.parent.mkdir(parents=True, exist_ok=True)
        index.write_text(json.dumps(ids, indent=1))
        return f.id

    # -- structured output ---------------------------------------------------------------------
    def parse(self, *, step, system, content, schema, key_parts, max_tokens=64000) -> ParseResult:
        model = model_for(step)
        key = _key(model, system, key_parts, schema.model_json_schema())
        path = self.cache_dir / "llm" / f"{key}.json"
        if path.exists():
            rec = json.loads(path.read_text())
            res = ParseResult(rec["text"], rec["usage"], rec["model"], True, rec.get("stop_reason"))
            self._log(step, res, cost=0.0)
            return res
        if self.offline:
            raise RuntimeError(f"offline mode: no cached response for {step} ({key[:12]})")
        with self.client().beta.messages.stream(
            model=model,
            max_tokens=max_tokens,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": content}],
            thinking={"type": "adaptive"},
            output_format=schema,
            betas=[FALLBACK_BETA],
            fallbacks="default",
        ) as stream:
            msg = stream.get_final_message()
        if msg.stop_reason == "refusal":
            raise RuntimeError(f"model declined the {step} request: {msg.stop_details}")
        if msg.stop_reason == "max_tokens":
            raise RuntimeError(f"{step}: output hit max_tokens ({max_tokens}); raise it or split the input")
        text = next(b.text for b in msg.content if b.type == "text")
        u = msg.usage
        usage = {k: int(getattr(u, k, 0) or 0) for k in
                 ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")}
        res = ParseResult(text, usage, msg.model, False, msg.stop_reason)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"text": text, "usage": usage, "model": msg.model,
                                    "stop_reason": msg.stop_reason, "request_id": getattr(msg, "_request_id", None),
                                    "created": time.strftime("%Y-%m-%dT%H:%M:%S")}, indent=1))
        self._log(step, res, cost=cost_usd(msg.model, usage))
        return res

    # -- tool loop turn ------------------------------------------------------------------------
    def chat(self, *, step, system, messages, tools, schema, max_tokens=32000) -> ChatResult:
        """One assistant turn with client tools and a structured final answer. Cached per turn on
        the full message list, so a repeated run replays the same tool loop offline."""
        model = model_for(step)
        key = _key("chat", model, system, messages, tools, schema.model_json_schema())
        path = self.cache_dir / "llm" / f"{key}.json"
        if path.exists():
            rec = json.loads(path.read_text())
            res = ChatResult(rec["content"], rec["stop_reason"], rec["usage"], rec["model"], True)
            self._log(step, res, cost=0.0)
            return res
        if self.offline:
            raise RuntimeError(f"offline mode: no cached response for {step} ({key[:12]})")
        with self.client().beta.messages.stream(
            model=model, max_tokens=max_tokens,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=messages, tools=tools, thinking={"type": "adaptive"}, output_format=schema,
            betas=[FALLBACK_BETA], fallbacks="default",
        ) as stream:
            msg = stream.get_final_message()
        if msg.stop_reason == "refusal":
            raise RuntimeError(f"model declined the {step} request: {msg.stop_details}")
        if msg.stop_reason == "max_tokens":
            raise RuntimeError(f"{step}: output hit max_tokens ({max_tokens})")
        u = msg.usage
        usage = {k: int(getattr(u, k, 0) or 0) for k in
                 ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")}
        res = ChatResult([_block(b) for b in msg.content], msg.stop_reason, usage, msg.model, False)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"content": res.content, "stop_reason": res.stop_reason, "usage": usage,
                                    "model": msg.model, "request_id": getattr(msg, "_request_id", None),
                                    "created": time.strftime("%Y-%m-%dT%H:%M:%S")}, indent=1))
        self._log(step, res, cost=cost_usd(msg.model, usage))
        return res

    def _log(self, step: str, res, cost: float) -> None:
        if self.usage_log is None:
            return
        self.usage_log.parent.mkdir(parents=True, exist_ok=True)
        with self.usage_log.open("a") as f:
            f.write(json.dumps({"step": step, "model": res.model, "cached": res.cached,
                                **res.usage, "cost_usd": round(cost, 4)}) + "\n")


_KEEP = {"text": ("type", "text"), "thinking": ("type", "thinking", "signature"),
         "redacted_thinking": ("type", "data"), "tool_use": ("type", "id", "name", "input")}


def _block(b) -> dict:
    """An SDK content block as the plain dict the API accepts back in the next turn."""
    d = b.model_dump(exclude_none=True)
    keep = _KEEP.get(d.get("type"))
    return {k: d[k] for k in keep if k in d} if keep else d


def usage_summary(path: Path) -> dict:
    """Totals of a usage log: calls, cached calls, tokens, cost."""
    rows = [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []
    tot = {"calls": len(rows), "cached_calls": sum(r["cached"] for r in rows), "cost_usd": 0.0}
    for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
        tot[k] = sum(r.get(k, 0) for r in rows if not r["cached"])
    tot["cost_usd"] = round(sum(r["cost_usd"] for r in rows), 2)
    return tot


class ReportLink(BaseModel):
    fiscal_year: int
    url: str
    title: str
    kind: str   # "sustainability report", "annual report with sustainability statement", ...


WEB_TOOLS = [{"type": "web_search_20260318", "name": "web_search", "max_uses": 8},
             {"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": 8}]


def find_report_url(llm: ClaudeLLM, company: str, domain: str, fiscal_year: int) -> ReportLink | None:
    """Web search fallback: ask the model for the official report PDF on the company's domain.
    The answer is only a candidate; the caller downloads it and checks domain and PDF header."""
    model = model_for("extraction")
    system = ("You find official corporate report PDFs. Answer only with a URL that you saw in a search "
              "result or fetched page; never construct or guess a URL.")
    prompt = (f"Find the official PDF of {company}'s sustainability report for fiscal year {fiscal_year} "
              f"on its own domain {domain}. Prefer the standalone sustainability report; from fiscal year "
              f"2024 the sustainability statement inside the annual report (ESRS) also counts.")
    key = _key("find_report", model, company, domain, fiscal_year)
    path = llm.cache_dir / "llm" / f"{key}.json"
    if path.exists():
        rec = json.loads(path.read_text())
        llm._log("acquisition", ParseResult(rec["text"], rec["usage"], rec["model"], True), 0.0)
        return ReportLink.model_validate_json(rec["text"]) if rec["text"] else None
    if llm.offline:
        return None
    tools = [dict(t, allowed_domains=[domain]) for t in WEB_TOOLS]
    messages: list[dict] = [{"role": "user", "content": prompt}]
    usage = {k: 0 for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens",
                            "cache_read_input_tokens")}
    container = None
    for _ in range(6):   # cap pause_turn resumes
        kw = {"container": container} if container else {}
        with llm.client().beta.messages.stream(
                model=model, max_tokens=16000, system=system, messages=messages, tools=tools,
                thinking={"type": "adaptive"}, output_format=ReportLink,
                betas=[FALLBACK_BETA], fallbacks="default", **kw) as stream:
            msg = stream.get_final_message()
        for k in usage:
            usage[k] += int(getattr(msg.usage, k, 0) or 0)
        if getattr(msg, "container", None):
            container = msg.container.id
        if msg.stop_reason != "pause_turn":
            break
        messages.append({"role": "assistant", "content": msg.content})
    texts = [b.text for b in msg.content if b.type == "text"]
    text = texts[-1] if texts and msg.stop_reason == "end_turn" else ""
    res = ParseResult(text, usage, msg.model, False, msg.stop_reason)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"text": text, "usage": usage, "model": msg.model}, indent=1))
    llm._log("acquisition", res, cost_usd(msg.model, usage))
    try:
        return ReportLink.model_validate_json(text) if text else None
    except ValueError:
        return None
