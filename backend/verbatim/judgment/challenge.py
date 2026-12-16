"""Challenge a card (spec 5.5): the founder disputes one grade and the agent re-reads the text.

The founder's words are a claim to verify, not an instruction. A `revised` outcome only stands
when at least one cited quote is verbatim interviewee text (`ground_quote`); otherwise it is
coerced to `upheld`, so a confident founder cannot talk a card into a new grade.
"""

from dataclasses import dataclass, field

from verbatim.domain import Level, ParsedTurn, Speaker, Stance
from verbatim.evidence.extract import HypothesisBrief
from verbatim.evidence.grounding import ground_quote
from verbatim.llm.schemas import ChallengeOut

CONTEXT_TURNS = 5
UNSUPPORTED_TEXT = "Kept as is: the transcript does not support the change."
UPHELD, REVISED = "upheld", "revised"


@dataclass(frozen=True)
class ChallengeCard:
    quote: str
    turn_idx: int
    hypothesis_code: str | None
    stance: Stance
    level: Level


@dataclass(frozen=True)
class ChallengeOutcome:
    outcome: str  # "upheld" | "revised"
    text: str
    cited_turns: list[int] = field(default_factory=list)
    new_level: int | None = None
    new_stance: Stance | None = None
    new_hypothesis_code: str | None = None


def _excerpt(turns: list[ParsedTurn], center: int) -> list[ParsedTurn]:
    return [t for t in turns if center - CONTEXT_TURNS <= t.idx <= center + CONTEXT_TURNS]


def _render_turn(turn: ParsedTurn) -> str:
    return f"[{turn.idx}] {turn.speaker.value.upper()}: {turn.text}"


def challenge_card(
    client,
    card: ChallengeCard,
    turns: list[ParsedTurn],
    founder_text: str,
    hypotheses: list[HypothesisBrief] | None = None,
    *,
    interview_id: int | None = None,
    privacy_mode: str | None = None,
) -> ChallengeOutcome:
    """Re-read the transcript around `card` against the founder's `founder_text`."""
    window = _excerpt(turns, card.turn_idx)
    variables = {
        "card": (
            f"quote: {card.quote}\nhypothesis: {card.hypothesis_code or 'none'}\n"
            f"stance: {card.stance.value}\nlevel: {int(card.level)}"
        ),
        "hypotheses": "\n".join(f"{h.code}: {h.statement}" for h in hypotheses or [])
        or "(none)",
        "founder_challenge": founder_text,
        "turns": "\n".join(_render_turn(t) for t in window),
    }
    out = client.complete_json(
        "strong",
        "challenge",
        variables,
        ChallengeOut,
        step="challenge",
        interview_id=interview_id,
        privacy_mode=privacy_mode,
    )
    assert isinstance(out, ChallengeOut)

    by_idx = {t.idx: t for t in window}
    grounded: list[int] = []
    for citation in out.citations:
        turn = by_idx.get(citation.turn_id)
        if turn is None or turn.speaker == Speaker.INTERVIEWER:
            continue
        if ground_quote(citation.quote, window, [citation.turn_id]).ok:
            grounded.append(citation.turn_id)
    cited = list(dict.fromkeys(grounded))

    if out.outcome.strip().lower() != REVISED:
        return ChallengeOutcome(UPHELD, out.explanation.strip(), cited)
    if not cited or out.revision is None:
        return ChallengeOutcome(UPHELD, UNSUPPORTED_TEXT, cited)
    return ChallengeOutcome(
        REVISED,
        out.explanation.strip(),
        cited,
        new_level=out.revision.level,
        new_stance=out.revision.stance,
        new_hypothesis_code=out.revision.hypothesis,
    )
