"""Quote grounding: every quote shown to the founder must exist in the transcript.

Quotes are matched against the cited turns only, in a normalised space (typography,
case and punctuation removed, except separators inside numbers), then mapped back to character offsets in the original
turn text. Interviewer words are never evidence.
"""

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

from rapidfuzz import fuzz

from verbatim.domain import ParsedTurn, Speaker

MIN_WORD_CHARS = 3
MIN_SPAN_RATIO = 0.8

_TYPOGRAPHY = {
    "’": "'",
    "‘": "'",
    "“": '"',
    "”": '"',
    "…": "...",
}
_KEPT = re.compile(r"[\w\s]")
_SPACE = re.compile(r"\s")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_WORD_CHAR = re.compile(r"\w")

# Negation words in normalised form (apostrophes are gone: "can't" -> "cant"). A fuzzy
# match must keep the quote's negations identical to the transcript's, in order.
NEGATION_TOKENS = frozenset(
    {
        # English
        "not", "no", "never", "nothing", "nobody", "none", "nowhere", "neither", "nor",
        "without", "cannot",
        "cant", "dont", "doesnt", "didnt", "wont", "wouldnt", "isnt", "arent", "wasnt",
        "werent", "couldnt", "shouldnt", "havent", "hasnt", "hadnt", "aint",
        # French
        "ne", "pas", "jamais", "rien", "sans", "aucun", "aucune", "personne", "guère",
        "nul", "nulle",
    }
)  # fmt: skip

_Reject = Literal["number_mismatch", "negation_mismatch"]


@dataclass(frozen=True)
class GroundingResult:
    ok: bool
    turn_idx: int | None = None
    char_start: int | None = None
    char_end: int | None = None  # exclusive
    method: Literal["exact", "fuzzy", "none"] = "none"
    reason: str | None = None
    # The turn's own text[char_start:char_end]: what the founder is shown (None when not ok).
    matched_text: str | None = None


@dataclass(frozen=True)
class _Match:
    rank: int
    turn: ParsedTurn
    start: int
    end: int
    method: Literal["exact", "fuzzy"]


def _is_kept(ch: str) -> bool:
    # Combining marks stay so a decomposed accent is not stripped from its letter.
    return bool(_KEPT.match(ch)) or unicodedata.category(ch).startswith("M")


def normalize(s: str) -> tuple[str, list[int]]:
    """Return the normalised text and, per normalised char, its index in `s`.

    Typographic quotes and the ellipsis are straightened, text is lowercased,
    characters that are neither word characters nor whitespace are dropped (a "." or
    "," between two digits is kept: "4.50" is not "450") and whitespace runs
    collapse to one space (mapped to the run's first character). The result is
    stripped, so the map and the string always have equal length.
    """
    chars: list[tuple[str, int]] = []
    for i, ch in enumerate(s):
        if ch in ".," and 0 < i < len(s) - 1 and s[i - 1].isdecimal() and s[i + 1].isdecimal():
            chars.append((ch, i))
            continue
        for c in _TYPOGRAPHY.get(ch, ch).lower():
            if _is_kept(c):
                chars.append((c, i))

    out: list[str] = []
    idx_map: list[int] = []
    for c, i in chars:
        if _SPACE.match(c):
            if not out or out[-1] == " ":
                continue
            c = " "
        out.append(c)
        idx_map.append(i)
    if out and out[-1] == " ":
        out.pop()
        idx_map.pop()
    return "".join(out), idx_map


def _word_chars(norm: str) -> int:
    return len(_WORD_CHAR.findall(norm))


def _numbers_preserved(norm_quote: str, norm_span: str) -> bool:
    """True when the quote's numbers appear, in order, among the span's numbers."""
    span_numbers = iter(_NUMBER.findall(norm_span))
    return all(n in span_numbers for n in _NUMBER.findall(norm_quote))


def _negations(norm: str) -> list[str]:
    return [tok for tok in norm.split(" ") if tok in NEGATION_TOKENS]


def _fuzzy_rejection(norm_quote: str, norm_span: str) -> _Reject | None:
    """Why a fuzzy match must not stand: it changed a number or a negation."""
    if not _numbers_preserved(norm_quote, norm_span):
        return "number_mismatch"
    if _negations(norm_quote) != _negations(norm_span):
        return "negation_mismatch"
    return None


def _search(
    norm_quote: str, norm_turn: str, fuzzy_min: int
) -> tuple[int, int, int, Literal["exact", "fuzzy"]] | _Reject | None:
    """Find the quote in the turn: (score, start, end, method) in normalised space."""
    # Exact matches start and end on word boundaries ("agree" is not inside "disagree").
    exact = re.search(r"(?<!\S)" + re.escape(norm_quote) + r"(?!\S)", norm_turn)
    if exact is not None:
        return 100, exact.start(), exact.end(), "exact"
    al = fuzz.partial_ratio_alignment(norm_quote, norm_turn, score_cutoff=fuzzy_min)
    if al is None or al.score < fuzzy_min:
        return None
    # A short fragment of the quote must not stand in for the whole quote.
    if al.dest_end - al.dest_start < MIN_SPAN_RATIO * len(norm_quote):
        return None
    # The alignment window can start or end mid-word (or on a space): snap to whole words.
    ns, ne = al.dest_start, al.dest_end
    while ns < ne and norm_turn[ns] == " ":
        ns += 1
    while ne > ns and norm_turn[ne - 1] == " ":
        ne -= 1
    while ns > 0 and norm_turn[ns - 1] != " ":
        ns -= 1
    while ne < len(norm_turn) and norm_turn[ne] != " ":
        ne += 1
    # Fuzzy matching must never let a changed number or negation through.
    rejection = _fuzzy_rejection(norm_quote, norm_turn[ns:ne])
    if rejection is not None:
        return rejection
    return round(al.score), ns, ne, "fuzzy"


def _best_match(
    norm_quote: str, turns: list[ParsedTurn], fuzzy_min: int
) -> tuple[_Match | None, _Reject | None]:
    """Best match over `turns` (exact beats fuzzy; highest fuzzy score wins).

    Also reports why a fuzzy candidate was rejected (the first such reason seen).
    """
    best: _Match | None = None
    rejection: _Reject | None = None
    for turn in turns:
        norm_turn, idx_map = normalize(turn.text)
        hit = _search(norm_quote, norm_turn, fuzzy_min)
        if isinstance(hit, str):
            rejection = rejection or hit
            continue
        if hit is None:
            continue
        score, ns, ne, method = hit
        rank = score + (1000 if method == "exact" else 0)
        if best is None or rank > best.rank:
            best = _Match(rank, turn, idx_map[ns], idx_map[ne - 1] + 1, method)
    return best, rejection


def ground_quote(
    quote: str,
    turns: list[ParsedTurn],
    cited_turn_ids: list[int],
    fuzzy_min: int = 90,
) -> GroundingResult:
    """Check that `quote` appears in one of the cited turns, and where.

    `cited_turn_ids` are ParsedTurn.idx values; ids not in `turns` are ignored.
    Interviewee (and unknown-speaker) turns are searched first. A quote found only
    in an interviewer turn is rejected: interviewer words are never evidence. A fuzzy
    match whose numbers or negations differ from the quote's is rejected as
    "number_mismatch" / "negation_mismatch".
    On success `matched_text` is the transcript's own wording for the matched span.
    """
    norm_quote, _ = normalize(quote)
    if _word_chars(norm_quote) < MIN_WORD_CHARS:
        return GroundingResult(ok=False, reason="too_short")

    by_idx = {t.idx: t for t in turns}
    cited = [by_idx[i] for i in dict.fromkeys(cited_turn_ids) if i in by_idx]
    if not cited:
        return GroundingResult(ok=False, reason="unknown_turn")

    speakers = [t for t in cited if t.speaker != Speaker.INTERVIEWER]
    match, rejection = _best_match(norm_quote, speakers, fuzzy_min)
    if match is not None:
        return GroundingResult(
            ok=True,
            turn_idx=match.turn.idx,
            char_start=match.start,
            char_end=match.end,
            method=match.method,
            matched_text=match.turn.text[match.start : match.end],
        )

    interviewers = [t for t in cited if t.speaker == Speaker.INTERVIEWER]
    if _best_match(norm_quote, interviewers, fuzzy_min)[0] is not None:
        return GroundingResult(ok=False, reason="interviewer_turn")
    return GroundingResult(ok=False, reason=rejection or "unmatched")
