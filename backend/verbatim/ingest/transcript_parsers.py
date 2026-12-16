"""Parse VTT / SRT / plain-text transcripts into speaker turns and map speaker roles."""

import re
from dataclasses import replace
from typing import Literal

from verbatim.domain import ParsedTurn, Speaker


class EmptyTranscriptError(ValueError):
    """Raised when a transcript has no usable content."""


_TIMESTAMP = r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})"
_CUE_TIMING = re.compile(rf"({_TIMESTAMP})\s*-->\s*({_TIMESTAMP})")
_VOICE_TAG = re.compile(r"<v(?:\.[^\s>]+)*\s+([^>]+)>")
_ANY_TAG = re.compile(r"<[^>]*>")
# "Name: text" where Name is 1-4 words, starting with a letter (so "10:30 ..." never matches).
_NAME_PREFIX = re.compile(r"^([^\W\d_][\w'.\-]*(?: [\w'.\-]+){0,3}):\s+(\S.*)$")

# A line that still looks like a speaker label: a colon within its first 40 characters.
_LABEL_LIKE = re.compile(r"^.{0,39}:(?:\s|$)")

# (raw_speaker, start_s, end_s, text) before merging
_Cue = tuple[str | None, float | None, float | None, str]


def _seconds(h: str | None, m: str, s: str, ms: str) -> float:
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def _split_name_prefix(text: str) -> tuple[str | None, str]:
    match = _NAME_PREFIX.match(text)
    if match:
        return match.group(1).strip(), match.group(2).strip()
    return None, text


def _entries(lines: list[str]) -> list[tuple[str | None, str]]:
    """Group lines into (speaker, text). A `Name:` line starts a turn; other lines continue it.

    A continuation line that still looks like a label (a colon within its first 40 characters,
    e.g. `Rohan (host):` or `[00:01] Rohan:`) is never folded into the previous speaker: it
    starts a turn with an unknown speaker, so the caller is forced to ask for a speaker check.
    """
    entries: list[tuple[str | None, list[str]]] = []
    for line in (ln.strip() for ln in lines):
        if not line:
            continue
        speaker, body = _split_name_prefix(line)
        if speaker is None and entries and not _LABEL_LIKE.match(line):
            entries[-1][1].append(body)
        else:
            entries.append((speaker, [body]))
    return [(speaker, " ".join(parts)) for speaker, parts in entries]


def _timed_cues(text: str) -> list[_Cue]:
    """Cues of a VTT or SRT file; header, NOTE/STYLE blocks and cue ids carry no timing line."""
    cues: list[_Cue] = []
    for block in re.split(r"\n\s*\n", text):
        lines = block.split("\n")
        timing_at = next((i for i, ln in enumerate(lines) if "-->" in ln), None)
        if timing_at is None:
            continue
        timing = _CUE_TIMING.search(lines[timing_at])
        if timing is None:
            continue
        start = _seconds(*timing.group(2, 3, 4, 5))
        end = _seconds(*timing.group(7, 8, 9, 10))
        body = "\n".join(lines[timing_at + 1 :])
        # Split at every <v Name> tag: [text before, name, text, name, text, ...]
        parts = _VOICE_TAG.split(body)
        segments: list[tuple[str | None, str]] = []
        segments.extend(_entries(_ANY_TAG.sub("", parts[0]).split("\n")))
        for name, spoken in zip(parts[1::2], parts[2::2], strict=True):
            words = " ".join(_ANY_TAG.sub("", spoken).split())
            if words:
                segments.append((name.strip(), words))
        cues.extend((speaker, start, end, words) for speaker, words in segments if words)
    return cues


def _text_cues(text: str) -> list[_Cue]:
    """Entries of a plain-text transcript; blank lines end a turn."""
    cues: list[_Cue] = []
    for block in re.split(r"\n\s*\n", text):
        cues.extend((speaker, None, None, words) for speaker, words in _entries(block.split("\n")))
    return cues


def _merge(cues: list[_Cue]) -> list[ParsedTurn]:
    """Merge consecutive cues of the same named speaker; unlabelled cues stay separate."""
    merged: list[list] = []  # [speaker, start, end, text]
    for speaker, start, end, text in cues:
        if merged and speaker is not None and merged[-1][0] == speaker:
            merged[-1][2] = end
            merged[-1][3] += " " + text
        else:
            merged.append([speaker, start, end, text])
    return [ParsedTurn(i, Speaker.UNKNOWN, m[0], m[1], m[2], m[3]) for i, m in enumerate(merged)]


def parse_transcript(text: str, fmt: Literal["vtt", "srt", "txt"]) -> list[ParsedTurn]:
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise EmptyTranscriptError("Transcript is empty")
    cues = _text_cues(text) if fmt == "txt" else _timed_cues(text)
    if not cues:
        raise EmptyTranscriptError("Transcript is empty")
    return _merge(cues)


def assign_roles(
    turns: list[ParsedTurn], interviewer_name: str | None
) -> tuple[list[ParsedTurn], bool]:
    """Map raw speakers to roles. Returns (turns, needs_speaker_check)."""
    names = {t.raw_speaker for t in turns}
    wanted = interviewer_name.strip().casefold() if interviewer_name else None
    if wanted and None not in names and len(names) == 2:
        matches = [n for n in names if n.casefold() == wanted]
        if len(matches) == 1:
            roles = {
                n: Speaker.INTERVIEWER if n == matches[0] else Speaker.INTERVIEWEE for n in names
            }
            return [replace(t, speaker=roles[t.raw_speaker]) for t in turns], False
    return [replace(t, speaker=Speaker.UNKNOWN) for t in turns], True
