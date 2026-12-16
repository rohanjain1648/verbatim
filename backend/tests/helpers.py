"""Shared test helpers (importable as `helpers` from any test package)."""

from pathlib import Path

from verbatim.domain import ParsedTurn, Speaker

FIXTURES = Path(__file__).parent / "fixtures"


def read(name: str) -> str:
    """Return the text of a file in tests/fixtures."""
    return (FIXTURES / name).read_text(encoding="utf-8")


def pt(idx: int, speaker: str, text: str) -> ParsedTurn:
    """Build a ParsedTurn from a speaker string such as "interviewee"."""
    return ParsedTurn(
        idx=idx,
        speaker=Speaker(speaker),
        raw_speaker=None,
        start_s=None,
        end_s=None,
        text=text,
    )
