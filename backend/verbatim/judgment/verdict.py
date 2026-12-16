"""The agent's verdict on a hypothesis (spec 5.3): plain code over graded cards, never a model.

`compute_verdict` is a pure function: cards and interview metadata in, `VerdictFacts` out. A
model only ever writes the narrative around these facts, and `allowed_numbers` is the list of
numbers that narrative may state (Task 17 checks every number it writes against it).

Which cards count
    A card counts for a hypothesis when its status is not `rejected`, its *effective* hypothesis
    is that hypothesis, and its effective stance is supports or contradicts (neutral cards are
    context, not evidence). The effective grade is the model's own (hypothesis, stance, level),
    or, with `use_founder_edits=True`, the founder's re-tag wherever one is set and the model's
    otherwise. Pending, accepted and edited cards count alike; a rejection is the one founder
    action that moves the agent verdict (spec 5.3), so it applies in both modes.

The rules, in order (thresholds in `config.Thresholds`)
    1. Not enough evidence: fewer than `min_strong_interviewees` strong interviewees in all
       (`n_strong_pos + n_strong_neg`; an interviewee strong on both sides counts on both).
    2. Contradicted: `n_strong_pos < k` and (`C >= S` or `n_strong_neg >= n_strong_pos`).
    3. Supported: `n_strong_pos >= k` and `S >= support_ratio * C`.
    4. Mixed: anything else.
    "Strong" is a level at or above `strong_level`; a strong interviewee is counted once however
    many strong cards they have. `S` and `C` add up every counted card's ladder weight.

Warnings are attached to the facts, never merged into the verdict: `friends_strong`,
`segment_concentration` and `small_n`, always in that order.

The module also loads the engine's inputs from the database (`load_card_views`,
`load_interview_metas`) and registers `refresh_new_evidence_badges` as a post-process hook, so a
finished interview flags every hypothesis whose verdict would now change (spec 5.3, "New
interviews"). Nothing here commits: the caller (a route, or the hook runner) does.
"""

from collections import Counter
from dataclasses import dataclass

from sqlmodel import Session, col, select

from verbatim.config import Settings, Thresholds, get_settings
from verbatim.domain import (
    CardStatus,
    CardView,
    InterviewMeta,
    Level,
    Relationship,
    Stance,
    Verdict,
)
from verbatim.evidence.ladder import weight
from verbatim.models import EvidenceCard, Hypothesis, Interview, VerdictRound
from verbatim.pipeline import interview_graph

MAX_CITED = 12  # cards a narrative is given to cite

FRIENDS_STRONG = "friends_strong"
SEGMENT_CONCENTRATION = "segment_concentration"
SMALL_N = "small_n"

# Interviews whose cards count: finished ones, and those whose post-process hooks are running
# (their cards are saved before the hooks run, and the badge hook must see the new interview).
COUNTED_STATUSES = ("done", "processing")

_VOTES = (Stance.SUPPORTS, Stance.CONTRADICTS)


@dataclass(frozen=True)
class VerdictFacts:
    """Everything the verdict rests on. Computed by code; shown to the founder as is."""

    verdict: Verdict
    S: float  # support weight
    C: float  # contradiction weight
    n_strong_pos: int  # distinct interviewees with a strong supporting card
    n_strong_neg: int  # distinct interviewees with a strong contradicting card
    n_interviews_total: int
    warnings: list[str]
    cited_card_ids: list[int]
    # Cards the founder rejected for this hypothesis, by the model's stance. Always both keys.
    excluded_by_founder: dict[str, int]
    n_counted_cards: int = 0


@dataclass(frozen=True)
class _Counted:
    """A card that counts, at the grade it counts with."""

    card_id: int
    interview_id: int
    stance: Stance
    level: Level


# ----------------------------------------------------------------------------- the engine


def _effective(card: CardView, use_founder_edits: bool) -> tuple[int | None, Stance, Level]:
    if not use_founder_edits:
        return card.hypothesis_id, card.stance, card.level
    return (
        card.hypothesis_id if card.founder_hypothesis_id is None else card.founder_hypothesis_id,
        card.stance if card.founder_stance is None else card.founder_stance,
        card.level if card.founder_level is None else card.founder_level,
    )


def _counted(cards: list[CardView], hypothesis_id: int, use_founder_edits: bool) -> list[_Counted]:
    counted = []
    for card in cards:
        if card.status == CardStatus.REJECTED:
            continue
        on, stance, level = _effective(card, use_founder_edits)
        if on == hypothesis_id and stance in _VOTES:
            counted.append(_Counted(card.id, card.interview_id, stance, level))
    return counted


def _excluded(cards: list[CardView], hypothesis_id: int) -> dict[str, int]:
    """Rejected cards of the hypothesis by the model's stance: what the founder took out."""
    excluded = {stance.value: 0 for stance in _VOTES}
    for card in cards:
        if (
            card.status == CardStatus.REJECTED
            and card.hypothesis_id == hypothesis_id
            and card.stance in _VOTES
        ):
            excluded[card.stance.value] += 1
    return excluded


def _strong_interviewees(counted: list[_Counted], stance: Stance, t: Thresholds) -> set[int]:
    return {c.interview_id for c in counted if c.stance == stance and c.level >= t.strong_level}


def _decide(S: float, C: float, n_pos: int, n_neg: int, k: int, t: Thresholds) -> Verdict:
    if n_pos + n_neg < t.min_strong_interviewees:
        return Verdict.NOT_ENOUGH
    if n_pos < k and (C >= S or n_neg >= n_pos):
        return Verdict.CONTRADICTED
    if n_pos >= k and S >= t.support_ratio * C:
        return Verdict.SUPPORTED
    return Verdict.MIXED


def _warnings(
    counted: list[_Counted],
    strong_supporters: set[int],
    interviews: dict[int, InterviewMeta],
    t: Thresholds,
) -> list[str]:
    warnings = []
    if strong_supporters:
        friends = sum(
            1
            for i in strong_supporters
            if i in interviews and interviews[i].relationship == Relationship.FRIEND_FAMILY
        )
        if friends / len(strong_supporters) > t.friends_strong_warning:
            warnings.append(FRIENDS_STRONG)
    if counted:
        # An interview missing from `interviews` is a segment of its own: it never piles up.
        segments = Counter(
            interviews[c.interview_id].segment
            if c.interview_id in interviews
            else f"unknown interview {c.interview_id}"
            for c in counted
        )
        if max(segments.values()) / len(counted) > t.segment_warning:
            warnings.append(SEGMENT_CONCENTRATION)
    if len(interviews) < t.small_n:
        warnings.append(SMALL_N)
    return warnings


def _cited(counted: list[_Counted]) -> list[int]:
    """Contradictions first, then supports; strongest level first, then lowest id; at most 12."""
    ranked = sorted(counted, key=lambda c: (c.stance != Stance.CONTRADICTS, -c.level, c.card_id))
    return [c.card_id for c in ranked[:MAX_CITED]]


def compute_verdict(
    cards: list[CardView],
    interviews: dict[int, InterviewMeta],
    hypothesis_id: int,
    k: int,
    t: Thresholds,
    use_founder_edits: bool = False,
) -> VerdictFacts:
    """The verdict on `hypothesis_id` given the project's cards and interviews (module docstring).

    `interviews` is every interview of the project that counts (`n_interviews_total` is its
    size); `k` is the founder's threshold for the hypothesis. By default only the model's grades
    are used: that is the agent verdict, frozen at the blind call. `use_founder_edits=True` gives
    the "with your edits" figure. `excluded_by_founder` reads the model's grade in both modes.
    """
    counted = _counted(cards, hypothesis_id, use_founder_edits)
    S = sum((weight(c.level, t) for c in counted if c.stance == Stance.SUPPORTS), 0.0)
    C = sum((weight(c.level, t) for c in counted if c.stance == Stance.CONTRADICTS), 0.0)
    strong_supporters = _strong_interviewees(counted, Stance.SUPPORTS, t)
    strong_contradicters = _strong_interviewees(counted, Stance.CONTRADICTS, t)
    n_pos, n_neg = len(strong_supporters), len(strong_contradicters)
    return VerdictFacts(
        verdict=_decide(S, C, n_pos, n_neg, k, t),
        S=S,
        C=C,
        n_strong_pos=n_pos,
        n_strong_neg=n_neg,
        n_interviews_total=len(interviews),
        warnings=_warnings(counted, strong_supporters, interviews, t),
        cited_card_ids=_cited(counted),
        excluded_by_founder=_excluded(cards, hypothesis_id),
        n_counted_cards=len(counted),
    )


def _number(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.1f}"


def allowed_numbers(facts: VerdictFacts, k: int) -> set[str]:
    """The numbers a narrative about `facts` may state, as strings (Task 17's number check).

    These are the counts and weights code computed: S and C (a whole number as an integer,
    otherwise one decimal, "0.5"), the strong interviewees on each side, the project's interview
    total, how many cards are cited, how many counted, the founder's `k` (which is not part of
    the facts), and the cards the founder excluded: each side's count and their total.

    Deliberately absent: card ids (a citation is not a quantity), level names and the other
    thresholds. A checker should strip citations and level labels before it compares.
    """
    excluded = facts.excluded_by_founder
    numbers = [
        facts.S,
        facts.C,
        facts.n_strong_pos,
        facts.n_strong_neg,
        facts.n_interviews_total,
        len(facts.cited_card_ids),
        facts.n_counted_cards,
        k,
        *excluded.values(),
        sum(excluded.values()),
    ]
    return {_number(n) for n in numbers}


# ----------------------------------------------------------------------------- the inputs


def load_interview_metas(session: Session, project_id: int) -> dict[int, InterviewMeta]:
    """The project's interviews that count (`COUNTED_STATUSES`), by id."""
    rows = session.exec(
        select(Interview).where(
            Interview.project_id == project_id, col(Interview.status).in_(COUNTED_STATUSES)
        )
    ).all()
    return {
        row.id or 0: InterviewMeta(row.id or 0, row.segment, Relationship(row.relationship))
        for row in rows
    }


def _card_view(row: EvidenceCard) -> CardView:
    return CardView(
        id=row.id or 0,
        interview_id=row.interview_id,
        hypothesis_id=row.hypothesis_id,
        stance=Stance(row.stance),
        level=Level(row.level),
        status=CardStatus(row.founder_status),
        founder_hypothesis_id=row.founder_hypothesis_id,
        founder_stance=None if row.founder_stance is None else Stance(row.founder_stance),
        founder_level=None if row.founder_level is None else Level(row.founder_level),
    )


def load_card_views(session: Session, project_id: int) -> list[CardView]:
    """Every card of the project's counting interviews (`COUNTED_STATUSES`), in id order."""
    rows = session.exec(
        select(EvidenceCard)
        .join(Interview, col(EvidenceCard.interview_id) == col(Interview.id))
        .where(Interview.project_id == project_id, col(Interview.status).in_(COUNTED_STATUSES))
        .order_by(col(EvidenceCard.id))
    ).all()
    return [_card_view(row) for row in rows]


# ----------------------------------------------------------------------------- the badge hook


def _frozen_agent_verdict(session: Session, hypothesis_id: int) -> str | None:
    """The agent verdict of the hypothesis's latest round (highest `round_no`), if frozen."""
    latest = session.exec(
        select(VerdictRound)
        .where(VerdictRound.hypothesis_id == hypothesis_id)
        .order_by(col(VerdictRound.round_no).desc())
        .limit(1)
    ).first()
    if latest is None or not latest.agent_json:
        return None
    verdict = latest.agent_json.get("verdict")
    return verdict if isinstance(verdict, str) else None


def refresh_new_evidence_badges(
    session: Session, interview_id: int, settings: Settings | None = None
) -> None:
    """Flag each hypothesis of the interview's project whose verdict moved since its last round.

    The current agent verdict (the model's grades, rejections applied) is compared with the one
    frozen in the hypothesis's latest `VerdictRound`; where they differ, `new_evidence` is set.
    A hypothesis with no round, or whose latest round has no frozen verdict yet, is left alone:
    there is nothing to be "new" against. The badge is only ever raised here; a new blind round
    clears it. Safe to run again. The pipeline passes its settings (see
    `interview_graph.POST_PROCESS_HOOKS`); the hook never commits.
    """
    interview = session.get(Interview, interview_id)
    if interview is None:
        return
    t = (settings or get_settings()).t
    hypotheses = session.exec(
        select(Hypothesis).where(Hypothesis.project_id == interview.project_id)
    ).all()
    cards = load_card_views(session, interview.project_id)
    interviews = load_interview_metas(session, interview.project_id)
    for hypothesis in hypotheses:
        frozen = _frozen_agent_verdict(session, hypothesis.id or 0)
        if frozen is None:
            continue
        current = compute_verdict(cards, interviews, hypothesis.id or 0, hypothesis.k_threshold, t)
        if current.verdict != frozen:
            hypothesis.new_evidence = True
            session.add(hypothesis)


# Appended last of the hooks so far; `pipeline/hook_registry.py` fixes the order of the imports.
interview_graph.register_post_process_hook(refresh_new_evidence_badges)
