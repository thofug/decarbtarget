import json
from pathlib import Path

import pytest

pytest.importorskip("pydantic")
pytest.importorskip("pypdf")

from decarbtarget.agent.llm import ParseResult  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


class FakeLLM:
    """Replays recorded responses in order; records what it was sent. No API calls."""

    def __init__(self, responses: list[str]):
        self.responses = list(responses)
        self.calls: list[dict] = []
        self.uploads: list[str] = []

    def upload(self, data: bytes, name: str, sha: str) -> str:
        assert data.startswith(b"%PDF")
        self.uploads.append(name)
        return f"file_{len(self.uploads)}"

    def parse(self, *, step, system, content, schema, key_parts, max_tokens=64000):
        self.calls.append({"step": step, "content": content, "key_parts": key_parts})
        return ParseResult(self.responses.pop(0), {"input_tokens": 10, "output_tokens": 5}, "fake", False)


@pytest.fixture
def report_pdf() -> Path:
    return FIX / "report_2025.pdf"


@pytest.fixture
def extraction_json() -> str:
    return (FIX / "extraction_2025.json").read_text()


@pytest.fixture
def fake_llm():
    return FakeLLM
