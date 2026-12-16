"""The bias mirror (spec 5.4): factual, code-computed notes on the founder's own behaviour.

`compute_bias_mirror` is a pure function. Every note's text ends with `— worth a second look.`
and every number in it is computed here, never by a model. The notes are observations, not
verdicts: they do not change any grade or any verdict.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

from verbatim.config import Thresholds
from verbatim.domain import (
    VERDICT_RANK,
    CardStatus,
    CardView,
    InterviewMeta,
    Relationship,
    RoundView,
    Stance,
    Verdict,
)

TAIL = "— worth a second look."

# Order of the notes about one hypothesis; notes about the whole project come after them.
_HYPOTHESIS_KIND_ORDER = (
    "asymmetric_acceptance",
    "friends_supporters",
    "goalpost_moved",
    "belief_stickiness",
    "edits_moved_verdict",
)


@dataclass(frozen=True)
class BiasNote:
    kind: str
    hypothesis_code: str | None
    text: str
    evidence: dict[str, Any] = field(default_factory=dict)


def _ratio(value: float) -> Fraction:
    """A threshold as an exact fraction, so \"more than 0.30\" has no float rounding in it."""
    return Fraction(str(value))


def _code_key(code: str) -> tuple[int, int | str]:
    digits = re.search(r"\d+", code)
    return (0, int(digits.group())) if digits else (1, code)


def _note(kind: str, code: str | None, body: str, evidence: dict[str, Any]) -> BiasNote:
    return BiasNote(kind, code, f"{body} {TAIL}", evidence)


def _model_view(card: CardView) -> tuple[int | None, Stance]:
    """The hypothesis and stance the *model* gave (founder re-tags are deliberately ignored)."""
    return card.hypothesis_id, card.stance


def _asymmetric(
    cards: Sequence[CardView], code_of: Mapping[int, str], t: Thresholds
) -> list[BiasNote]:
    # per hypothesis: stance -> [kept, reviewed]
    tally: dict[int, dict[Stance, list[int]]] = defaultdict(
        lambda: {Stance.SUPPORTS: [0, 0], Stance.CONTRADICTS: [0, 0]}
    )
    for card in cards:
        hid, stance = _model_view(card)
        if hid is None or stance not in (Stance.SUPPORTS, Stance.CONTRADICTS):
            continue
        if card.status == CardStatus.PENDING:
            continue
        counts = tally[hid][stance]
        counts[1] += 1
        if card.status in (CardStatus.ACCEPTED, CardStatus.EDITED):
            counts[0] += 1
    notes = []
    for hid, by_stance in tally.items():
        (sk, sr), (ck, cr) = by_stance[Stance.SUPPORTS], by_stance[Stance.CONTRADICTS]
        if sr < t.asym_min_each or cr < t.asym_min_each:
            continue
        if Fraction(sk, sr) - Fraction(ck, cr) <= _ratio(t.asym_gap):
            continue
        code = code_of[hid]
        notes.append(
            _note(
                "asymmetric_acceptance",
                code,
                f"You kept {sk} of {sr} cards that support {code} and {ck} of {cr} that "
                "contradict it",
                {
                    "supports_kept": sk,
                    "supports_reviewed": sr,
                    "contradicts_kept": ck,
                    "contradicts_reviewed": cr,
                },
            )
        )
    return notes


def _friends(
    cards: Sequence[CardView],
    interviews: Mapping[int, InterviewMeta],
    code_of: Mapping[int, str],
    t: Thresholds,
) -> list[BiasNote]:
    supporters: dict[int, set[int]] = defaultdict(set)
    for card in cards:
        hid, stance = _model_view(card)
        if hid is None or stance != Stance.SUPPORTS or card.status == CardStatus.REJECTED:
            continue
        supporters[hid].add(card.interview_id)
    notes = []
    for hid, people in supporters.items():
        friends = sum(
            1
            for i in people
            if i in interviews and interviews[i].relationship == Relationship.FRIEND_FAMILY
        )
        if Fraction(friends, len(people)) <= _ratio(t.friends_supporters):
            continue
        code = code_of[hid]
        notes.append(
            _note(
                "friends_supporters",
                code,
                f"{friends} of the {len(people)} people cheering for {code} are friends or family",
                {"friends": friends, "supporters": len(people)},
            )
        )
    return notes


def _segment(
    cards: Sequence[CardView], interviews: Mapping[int, InterviewMeta], t: Thresholds
) -> list[BiasNote]:
    per_segment: Counter[str] = Counter(
        interviews[c.interview_id].segment
        for c in cards
        if c.status != CardStatus.REJECTED and c.interview_id in interviews
    )
    total = sum(per_segment.values())
    if not total:
        return []
    segment, count = min(per_segment.items(), key=lambda kv: (-kv[1], kv[0]))
    if Fraction(count, total) <= _ratio(t.segment_warning):
        return []
    percent = count * 100 // total
    return [
        _note(
            "segment_concentration",
            None,
            f"{percent}% of your evidence comes from one segment ({segment})",
            {"segment": segment, "cards": count, "total": total},
        )
    ]


def _goalposts(goalposts: Sequence[Mapping[str, Any]]) -> list[BiasNote]:
    notes = []
    for g in goalposts:
        code = g["code"]
        if g.get("added_after_lock"):
            notes.append(
                _note(
                    "goalpost_moved",
                    code,
                    f"You added {code} after the first interview was analysed",
                    {"added_after_lock": True},
                )
            )
        edits = g.get("versions_after_lock") or 0
        if edits > 0:
            plural = "edit" if edits == 1 else "edits"
            notes.append(
                _note(
                    "goalpost_moved",
                    code,
                    f"You changed {code} after it was locked ({edits} {plural})",
                    {"versions_after_lock": edits},
                )
            )
    return notes


def _rounds(rounds: Sequence[RoundView], prior: Mapping[int, int]) -> list[BiasNote]:
    notes = []
    for r in rounds:
        code = r.hypothesis_code
        pr = prior.get(r.hypothesis_id)
        if (
            r.founder_final_verdict is not None
            and r.final_confidence is not None
            and pr is not None
            and r.final_confidence >= pr
            and r.agent_verdict in (Verdict.CONTRADICTED, Verdict.NOT_ENOUGH)
        ):
            notes.append(
                _note(
                    "belief_stickiness",
                    code,
                    f"Your confidence in {code} stayed at {pr}% or rose, though the evidence "
                    f"says {r.agent_verdict.value}",
                    {
                        "prior_confidence": pr,
                        "final_confidence": r.final_confidence,
                        "agent_verdict": r.agent_verdict.value,
                    },
                )
            )
        if r.with_edits_verdict != r.agent_verdict:
            notes.append(
                _note(
                    "edits_moved_verdict",
                    code,
                    f"Your edits moved {code} from {r.agent_verdict.value} to "
                    f"{r.with_edits_verdict.value}",
                    {
                        "agent_verdict": r.agent_verdict.value,
                        "with_edits_verdict": r.with_edits_verdict.value,
                    },
                )
            )
    return notes


def _optimistic(rounds: Sequence[RoundView]) -> list[BiasNote]:
    optimistic = pessimistic = 0
    for r in rounds:
        final = r.founder_final_verdict
        if final is None or final == r.agent_verdict:
            continue
        if VERDICT_RANK[final] > VERDICT_RANK[r.agent_verdict]:
            optimistic += 1
        else:
            pessimistic += 1
    disagreements = optimistic + pessimistic
    if disagreements < 2 or optimistic <= pessimistic:
        return []
    return [
        _note(
            "optimistic_overrides",
            None,
            f"In {optimistic} of your {disagreements} disagreements with the agent you chose "
            "the more hopeful verdict",
            {"optimistic": optimistic, "pessimistic": pessimistic, "disagreements": disagreements},
        )
    ]


def compute_bias_mirror(
    cards: Sequence[CardView],
    interviews: Mapping[int, InterviewMeta],
    rounds: Sequence[RoundView],
    goalposts: Sequence[Mapping[str, Any]],
    prior_confidence: Mapping[int, int],
    t: Thresholds,
    code_by_id: Mapping[int, str] | None = None,
) -> list[BiasNote]:
    """Every bias note that applies, ordered by hypothesis code, then kind; project-wide last.

    `code_by_id` maps hypothesis ids to codes (default: `H<id>`). Safe on an empty project.
    """
    known = dict(code_by_id or {})

    class _Codes(dict[int, str]):
        def __missing__(self, key: int) -> str:
            return known.get(key, f"H{key}")

    code_of = _Codes()
    per_hypothesis = [
        *_asymmetric(cards, code_of, t),
        *_friends(cards, interviews, code_of, t),
        *_goalposts(goalposts),
        *_rounds(rounds, prior_confidence),
    ]
    per_hypothesis.sort(
        key=lambda n: (_code_key(n.hypothesis_code or ""), _HYPOTHESIS_KIND_ORDER.index(n.kind))
    )
    return [*per_hypothesis, *_segment(cards, interviews, t), *_optimistic(rounds)]
