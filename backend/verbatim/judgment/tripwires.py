"""Decisions and tripwires (spec 4 step 10): decide on the evidence, say what would change your mind.

A decision carries up to three tripwires: "if an interview shows `stance` on this hypothesis at
`min_level` or stronger, reopen this". `check_tripwires` runs when an interview finishes and
reopens the decision, by code, when a new interview's card matches (the model's grade counts: a
founder's re-tag cannot disarm a tripwire the founder set).
"""

from datetime import UTC, datetime
from typing import Any

from sqlmodel import Session, col, select

from verbatim.domain import CardStatus, Stance
from verbatim.models import Decision, EvidenceCard, Interview
from verbatim.pipeline import interview_graph

CHOICES = ("persevere", "pivot", "test_more", "kill")
MAX_TRIPWIRES = 3
ARMED, TRIGGERED = "armed", "triggered"


class DecisionError(ValueError):
    """A decision the founder must fix; the message is shown as is."""


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def current_decision(session: Session, project_id: int) -> Decision | None:
    return session.exec(
        select(Decision)
        .where(Decision.project_id == project_id, Decision.status != "superseded")
        .order_by(col(Decision.id).desc())
        .limit(1)
    ).first()


def clean_tripwires(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(raw) > MAX_TRIPWIRES:
        raise DecisionError("At most 3 tripwires")
    clean = []
    for tw in raw:
        try:
            stance = Stance(tw["stance"])
            level = int(tw["min_level"])
            hypothesis_id = int(tw["hypothesis_id"])
        except (KeyError, ValueError, TypeError):
            raise DecisionError("A tripwire needs a hypothesis, a stance and a minimum level") from None
        if stance == Stance.NEUTRAL or not 0 <= level <= 5:
            raise DecisionError("A tripwire needs a supports/contradicts stance and a level 0 to 5")
        clean.append(
            {
                "hypothesis_id": hypothesis_id,
                "stance": stance.value,
                "min_level": level,
                "text": str(tw.get("text") or "").strip(),
                "status": ARMED,
                "triggered_by": None,
            }
        )
    return clean


def make_decision(
    session: Session, project_id: int, choice: str, rationale: str, tripwires: list[dict[str, Any]]
) -> Decision:
    """Record a decision; it supersedes the project's previous one. Does not commit."""
    if choice not in CHOICES:
        raise DecisionError("Choice must be persevere, pivot, test_more or kill")
    if not rationale.strip():
        raise DecisionError("Write down why")
    wires = clean_tripwires(tripwires)
    previous = current_decision(session, project_id)
    if previous is not None:
        previous.status = "superseded"
        session.add(previous)
    decision = Decision(
        project_id=project_id, choice=choice, rationale=rationale.strip(), tripwires=wires
    )
    session.add(decision)
    session.flush()
    return decision


def check_tripwires(session: Session, interview_id: int) -> None:
    """Trip every armed tripwire of the current decision that this interview's cards match."""
    interview = session.get(Interview, interview_id)
    if interview is None:
        return
    decision = current_decision(session, interview.project_id)
    if decision is None or not decision.tripwires:
        return
    # Evidence from an interview that predates the decision cannot be "new" evidence.
    if interview.consent_at is not None and _aware(interview.consent_at) <= _aware(decision.at):
        return
    cards = session.exec(
        select(EvidenceCard)
        .where(
            EvidenceCard.interview_id == interview_id,
            EvidenceCard.founder_status != CardStatus.REJECTED.value,
        )
        .order_by(col(EvidenceCard.id))
    ).all()
    wires, tripped = [], False
    for tw in decision.tripwires:
        tw = dict(tw)
        if tw["status"] == ARMED:
            match = next(
                (
                    c
                    for c in cards
                    if c.hypothesis_id == tw["hypothesis_id"]
                    and c.stance == tw["stance"]
                    and c.level >= tw["min_level"]
                ),
                None,
            )
            if match is not None:
                tw["status"], tw["triggered_by"], tripped = TRIGGERED, match.id, True
        wires.append(tw)
    if tripped:
        decision.tripwires = wires
        decision.status = "reopened"
        session.add(decision)


interview_graph.register_post_process_hook(check_tripwires)
