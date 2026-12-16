"""Second opinion: when the first grader is unsure, a different model family regrades the card.

The second grader sees the hypotheses, the card's quote (the transcript's wording) and the turns
around it, never the first grade, its rationale or its confidence, so it cannot anchor on them.
When the two grades differ (level, stance or hypothesis) the card is flagged `needs_eye` and the
founder sees both. Grades are never averaged: `apply_second_opinions` only sets the flag.

The `second` role is a different model family from `strong` within a provider (`providers.family`,
tested), but a fallback can break that: the first grade on Ollama `qwen3:8b` and the second opinion
on Groq `qwen/qwen3-32b` are both qwen. So each opinion records `independent`, true only when
the two models' families differ, and a card whose second opinion is not independent is flagged
`needs_eye` too, even when the grades agree (fail closed: one family agreeing with itself proves
nothing).
"""

import dataclasses
from dataclasses import dataclass
from math import ceil

from verbatim.config import Thresholds
from verbatim.domain import Level, ParsedTurn, Stance
from verbatim.evidence.extract import (
    GroundedCard,
    HypothesisBrief,
    _flat,
    _provenance,
    _render_hypotheses,
    _render_turn,
)
from verbatim.evidence.grounding import normalize
from verbatim.llm.client import LlmClient
from verbatim.llm.providers import family
from verbatim.llm.schemas import SecondOpinionOut

SECOND_OPINION_STEP = "second_opinion"
CONTEXT_TURNS = 3  # turns shown on each side of the card's turn

CardKey = tuple[int, int, int]  # (turn_idx, char_start, char_end): the card's span


@dataclass(frozen=True)
class SecondOpinion:
    card_key: CardKey
    model: str
    level: Level
    stance: Stance
    # The briefs' own code for the hypothesis the second grader filed the quote under, or None.
    hypothesis_code: str | None
    agrees: bool  # True only when level, stance and hypothesis all match the first grade
    # True only when the second model is a different family from the card's first-grade model.
    independent: bool


def card_key(card: GroundedCard) -> CardKey:
    return (card.turn_idx, card.char_start, card.char_end)


def _code_key(code: str | None) -> str | None:
    """A hypothesis code in comparable form: None, "none" and blank are all "no hypothesis"."""
    if code is None or _flat(code).lower() in {"", "none", "null"}:
        return None
    return _flat(code).upper()


# ------------------------------------------------------------------ selection


def _wording_differs(card: GroundedCard) -> bool:
    """A fuzzy match whose transcript wording differs from the model's beyond typography."""
    return (
        card.grounding_method == "fuzzy"
        and normalize(card.quote)[0] != normalize(card.llm_quote)[0]
    )


def second_opinion_cap(n_cards: int, t: Thresholds) -> int:
    """How many of `n_cards` cards get a second opinion, before the always-selected ones."""
    return ceil(round(t.second_opinion_cap * n_cards, 9))


def select_for_second_opinion(cards: list[GroundedCard], t: Thresholds) -> list[GroundedCard]:
    """The cards that get a second opinion, most important first.

    1. Every card whose transcript wording differs from the model's beyond typography (fuzzy
       matches): always selected, even beyond the cap.
    2. Then, up to the cap `ceil(second_opinion_cap * len(cards))` in total, cards with
       `confidence < second_opinion_conf`, lowest confidence first.
    3. Then the L2/L3 border cards (the weak/strong line), lowest confidence first.

    A card is selected at most once; ties keep the order of `cards`.
    """
    cap = second_opinion_cap(len(cards), t)
    chosen = [i for i, card in enumerate(cards) if _wording_differs(card)]
    taken = set(chosen)

    def fill(candidates: list[int]) -> None:
        for i in sorted(candidates, key=lambda i: (cards[i].confidence, i)):
            if len(chosen) >= cap:
                return
            if i not in taken:
                taken.add(i)
                chosen.append(i)

    fill([i for i, c in enumerate(cards) if c.confidence < t.second_opinion_conf])
    fill([i for i, c in enumerate(cards) if c.level in (Level.L2, Level.L3)])
    return [cards[i] for i in chosen]


# ------------------------------------------------------------------ running it


def _context(card: GroundedCard, turns: list[ParsedTurn]) -> list[ParsedTurn]:
    """The card's turn and the CONTEXT_TURNS turns on each side, interviewer lines included."""
    return [t for t in turns if abs(t.idx - card.turn_idx) <= CONTEXT_TURNS]


def run_second_opinion(
    client: LlmClient,
    cards: list[GroundedCard],
    turns: list[ParsedTurn],
    hypotheses: list[HypothesisBrief],
    *,
    interview_id: int | None = None,
    privacy_mode: str | None = None,
) -> list[SecondOpinion]:
    """Regrade each card once with the `second` role. One opinion per card, in card order.

    `privacy_mode` is the project's per-call override (it only tightens the configured mode).

    The opinion agrees only when level, stance and hypothesis code all match the card's. Filing
    the quote under another hypothesis (or under none) is a disagreement, like a different level.

    An `LlmOutputError` or `ProvidersExhausted` from any card propagates: a partial second
    opinion must not pass for a complete one.
    """
    hypotheses_text = _render_hypotheses(hypotheses)
    codes = {_flat(h.code).upper(): h.code for h in hypotheses}
    opinions: list[SecondOpinion] = []
    for card in cards:
        out = client.complete_json(
            "second",
            "second_opinion",
            {
                "hypotheses": hypotheses_text,
                "quote": card.quote,
                "turns": "\n".join(_render_turn(t) for t in _context(card, turns)),
            },
            SecondOpinionOut,
            content="interview",
            step=SECOND_OPINION_STEP,
            interview_id=interview_id,
            privacy_mode=privacy_mode,
        )
        assert isinstance(out, SecondOpinionOut)
        model, _ = _provenance(client)
        level = Level(out.level)
        # As in extraction, a code that is not one of the briefs counts as no hypothesis.
        second_code = codes.get(_code_key(out.hypothesis_code) or "")
        opinions.append(
            SecondOpinion(
                card_key=card_key(card),
                model=model,
                level=level,
                stance=out.stance,
                hypothesis_code=second_code,
                agrees=(
                    level == card.level
                    and out.stance == card.stance
                    and _code_key(second_code) == _code_key(card.hypothesis_code)
                ),
                independent=family(model) != family(card.model),
            )
        )
    return opinions


def apply_second_opinions(
    cards: list[GroundedCard], opinions: list[SecondOpinion]
) -> list[GroundedCard]:
    """The cards, with `needs_eye=True` where the second grader disagreed or was not independent.

    A second opinion from the same model family as the first grade (after a provider fallback)
    cannot confirm anything, so it flags the card even when the grades agree. Nothing else
    changes: the first grade stays, the second is kept in its `SecondOpinion`, and the two are
    never averaged. An existing `needs_eye` flag is never cleared.
    """
    disagreed = {o.card_key for o in opinions if not o.agrees or not o.independent}
    return [
        dataclasses.replace(card, needs_eye=True) if card_key(card) in disagreed else card
        for card in cards
    ]
