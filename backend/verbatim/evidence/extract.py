"""Evidence-card extraction: the model proposes cards, code verifies every quote.

The transcript is cut into windows of interviewee turns (each with the interviewer question
just before it as context). Every window is one `extract_cards` call. Each card the model
proposes is checked in code: it may cite only quotable (interviewee) turns, and its quote must
be found in the transcript by `ground_quote`. What survives is stored with the transcript's own
wording (`GroundingResult.matched_text`), never the model's; the model's wording is kept as
`llm_quote` for audit. Interviewer words are never evidence.

The prompt is given the hypothesis briefs (code, statement, type) and the window text only:
never the founder's prior confidence, idea pitch or blind call.
"""

from dataclasses import dataclass, field
from typing import Literal

from verbatim.domain import CardKind, Level, ParsedTurn, Speaker, Stance
from verbatim.evidence.grounding import ground_quote
from verbatim.llm.client import LlmClient
from verbatim.llm.scheduler import estimate_tokens
from verbatim.llm.schemas import CardDraft, ExtractOut

DEFAULT_WINDOW_TOKENS = 2500
DEFAULT_OVERLAP_TOKENS = 200
EXTRACT_STEP = "extract"


@dataclass(frozen=True)
class HypothesisBrief:
    """What the extraction prompt may know about a hypothesis (nothing about the founder)."""

    code: str
    statement: str
    type: str


@dataclass(frozen=True)
class Window:
    """Turns sent in one call. Only `quotable_ids` (interviewee turns, never unknown) may be cited."""

    turns: list[ParsedTurn]
    quotable_ids: set[int]


@dataclass(frozen=True)
class GroundedCard:
    quote: str  # the transcript's wording for the matched span, never the model's
    llm_quote: str  # what the model wrote, kept for audit
    turn_ids: tuple[int, ...]  # the turns the model cited (all quotable)
    turn_idx: int  # the turn the quote was found in
    char_start: int
    char_end: int  # exclusive
    grounding_method: Literal["exact", "fuzzy"]
    hypothesis_code: str | None
    stance: Stance
    level: Level
    kinds: tuple[CardKind, ...]
    rationale: str
    confidence: float
    model: str
    prompt_version: str
    needs_eye: bool = False


@dataclass(frozen=True)
class ExtractionResult:
    cards: list[GroundedCard] = field(default_factory=list)
    # Drafts that failed verification, with the reason ("unmatched", "not_quotable", ...).
    rejected: list[tuple[CardDraft, str]] = field(default_factory=list)


# ------------------------------------------------------------------ windows


def _render_turn(turn: ParsedTurn) -> str:
    return f"[{turn.idx}] {turn.speaker.value.upper()}: {turn.text}"


def _cost(turn: ParsedTurn) -> int:
    """Estimated prompt tokens of one rendered line (label and newline included)."""
    return estimate_tokens(_render_turn(turn) + "\n")


def _units(turns: list[ParsedTurn], budget: int) -> list[list[tuple[ParsedTurn, int]]]:
    """One unit per quotable turn: that turn, preceded by the interviewer turn right before it.

    The question is context, so it is dropped when it would not fit beside the answer. A turn
    that alone exceeds the budget keeps its question: the unit is oversized either way.
    """
    units = []
    for i, turn in enumerate(turns):
        if turn.speaker == Speaker.INTERVIEWER:
            continue
        unit = [(turn, _cost(turn))]
        if i > 0 and turns[i - 1].speaker == Speaker.INTERVIEWER:
            question = (turns[i - 1], _cost(turns[i - 1]))
            if question[1] + unit[0][1] <= budget or unit[0][1] > budget:
                unit.insert(0, question)
        units.append(unit)
    return units


def _overlap_tail(
    window: list[tuple[ParsedTurn, int]], overlap_tokens: int
) -> list[tuple[ParsedTurn, int]]:
    """The last turns of `window` whose total cost fits in `overlap_tokens`."""
    tail: list[tuple[ParsedTurn, int]] = []
    total = 0
    for item in reversed(window):
        if total + item[1] > overlap_tokens:
            break
        tail.append(item)
        total += item[1]
    tail.reverse()
    return tail


def _make_window(items: list[tuple[ParsedTurn, int]]) -> Window:
    turns = [turn for turn, _ in items]
    return Window(
        turns=turns,
        quotable_ids={t.idx for t in turns if t.speaker == Speaker.INTERVIEWEE},
    )


def build_windows(
    turns: list[ParsedTurn],
    window_tokens: int = DEFAULT_WINDOW_TOKENS,
    overlap_tokens: int = DEFAULT_OVERLAP_TOKENS,
) -> list[Window]:
    """Cut a transcript into windows for extraction.

    Greedy over the interviewee turns in order. Each turn brings the interviewer turn just
    before it as context (not quotable). A window's estimated prompt size is at most
    `window_tokens`; consecutive windows share the last turns of the earlier one, totalling at
    most `overlap_tokens`, so an answer is not cut off from its lead-in. A single turn longer
    than `window_tokens` is its own window and is never dropped. Turns of unknown speaker are
    sent (as context) but never quotable: nobody attributed them, so they may be the
    interviewer's words, and interviewer words are never evidence.
    """
    if window_tokens <= 0 or overlap_tokens < 0 or overlap_tokens >= window_tokens:
        raise ValueError("window_tokens must be positive and overlap_tokens in [0, window_tokens)")
    windows: list[Window] = []
    current: list[tuple[ParsedTurn, int]] = []
    has_new = False  # False while `current` is only turns carried over from the last window
    for unit in _units(turns, window_tokens):
        unit_cost = sum(cost for _, cost in unit)
        if has_new and sum(c for _, c in current) + unit_cost > window_tokens:
            windows.append(_make_window(current))
            current = _overlap_tail(current, overlap_tokens)
            has_new = False
        while current and not has_new and sum(c for _, c in current) + unit_cost > window_tokens:
            current.pop(0)  # the carried overlap gives way to the new turn
        current.extend(unit)
        has_new = True
    if has_new:
        windows.append(_make_window(current))
    return windows


# ------------------------------------------------------------------ extraction


def _flat(text: str) -> str:
    return " ".join(text.split())


def _render_hypotheses(hypotheses: list[HypothesisBrief]) -> str:
    """One line per hypothesis from an explicit whitelist: code, type and statement."""
    if not hypotheses:
        return "(none)"
    return "\n".join(f"{_flat(h.code)} ({_flat(h.type)}): {_flat(h.statement)}" for h in hypotheses)


def _provenance(client: LlmClient) -> tuple[str, str]:
    """(model, prompt_version) of the call that just returned, from the client's run log."""
    entry = client.runlog.last()
    if entry is None:
        raise RuntimeError("the run log has no entry for the call that just returned")
    return entry.model, entry.prompt_version


def extract_cards(
    client: LlmClient,
    turns: list[ParsedTurn],
    hypotheses: list[HypothesisBrief],
    interview_id: int,
    *,
    language: str = "unknown",
    window_tokens: int = DEFAULT_WINDOW_TOKENS,
    overlap_tokens: int = DEFAULT_OVERLAP_TOKENS,
    privacy_mode: str | None = None,
) -> ExtractionResult:
    """Propose cards window by window and keep only those whose quote is in the transcript.

    `privacy_mode` is the project's per-call override (it only tightens the configured mode).

    An `LlmOutputError` or `ProvidersExhausted` from any window propagates: a partial
    extraction must not pass for a complete one. Cards are deduplicated by their span
    (turn, start, end), keeping the first; a repeat is dropped, not reported as rejected.
    """
    hypotheses_text = _render_hypotheses(hypotheses)
    codes = {_flat(h.code).upper(): h.code for h in hypotheses}
    cards: list[GroundedCard] = []
    rejected: list[tuple[CardDraft, str]] = []
    seen: set[tuple[int, int, int]] = set()
    for window in build_windows(turns, window_tokens, overlap_tokens):
        out = client.complete_json(
            "strong",
            "extract_cards",
            {
                "language": language,
                "hypotheses": hypotheses_text,
                "turns": "\n".join(_render_turn(t) for t in window.turns),
            },
            ExtractOut,
            step=EXTRACT_STEP,
            interview_id=interview_id,
            privacy_mode=privacy_mode,
        )
        assert isinstance(out, ExtractOut)
        model, prompt_version = _provenance(client)
        for d in out.cards:
            if not set(d.turn_ids) <= window.quotable_ids:
                rejected.append((d, "not_quotable"))
                continue
            grounding = ground_quote(d.quote, window.turns, d.turn_ids)
            if not grounding.ok:
                rejected.append((d, grounding.reason or "unmatched"))
                continue
            span = (grounding.turn_idx, grounding.char_start, grounding.char_end)
            if span in seen:
                continue
            seen.add(span)
            cards.append(
                GroundedCard(
                    quote=grounding.matched_text,
                    llm_quote=d.quote,
                    turn_ids=tuple(dict.fromkeys(d.turn_ids)),
                    turn_idx=grounding.turn_idx,
                    char_start=grounding.char_start,
                    char_end=grounding.char_end,
                    grounding_method=grounding.method,
                    hypothesis_code=(
                        codes.get(_flat(d.hypothesis_code).upper())
                        if d.hypothesis_code is not None
                        else None
                    ),
                    stance=d.stance,
                    level=Level(d.level),
                    kinds=tuple(dict.fromkeys(d.kinds)),
                    rationale=d.rationale,
                    confidence=d.confidence,
                    model=model,
                    prompt_version=prompt_version,
                )
            )
    return ExtractionResult(cards=cards, rejected=rejected)
