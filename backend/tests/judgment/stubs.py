"""Row builders for the judgment tests that need a database. Import as `from .stubs import ...`.

Each builder adds its row and commits, so the row has an id when it returns.
"""

from typing import Any

from sqlmodel import Session

from verbatim.models import EvidenceCard, Hypothesis, Interview, Project, VerdictRound


def _save(session: Session, row: Any) -> Any:
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def add_project(session: Session, name: str = "Fournil") -> Project:
    return _save(session, Project(name=name, idea="Bread subscriptions"))


def add_hypothesis(
    session: Session, project: Project, code: str = "H1", k_threshold: int = 3
) -> Hypothesis:
    return _save(
        session,
        Hypothesis(
            project_id=project.id,
            code=code,
            statement=f"Statement of {code}",
            type="problem",
            k_threshold=k_threshold,
        ),
    )


def add_interview(session: Session, project: Project, **fields: Any) -> Interview:
    """An interview that is `done`, a stranger, in the "bakers" segment, unless told otherwise."""
    values: dict[str, Any] = {
        "pseudonym": "P",
        "segment": "bakers",
        "source_type": "vtt",
        "status": "done",
    }
    values.update(fields)
    return _save(session, Interview(project_id=project.id, **values))


def add_card(
    session: Session,
    interview: Interview,
    hypothesis: Hypothesis | None,
    stance: str = "supports",
    level: int = 4,
    **fields: Any,
) -> EvidenceCard:
    values: dict[str, Any] = {"quote": "We bin forty euros of bread a day."}
    values.update(fields)
    return _save(
        session,
        EvidenceCard(
            interview_id=interview.id,
            hypothesis_id=hypothesis.id if hypothesis else None,
            stance=stance,
            level=level,
            **values,
        ),
    )


def add_round(
    session: Session, hypothesis: Hypothesis, verdict: str | None, round_no: int = 1
) -> VerdictRound:
    """A verdict round whose frozen agent verdict is `verdict` (None: nothing frozen yet)."""
    agent_json = None if verdict is None else {"verdict": verdict}
    return _save(
        session,
        VerdictRound(hypothesis_id=hypothesis.id, round_no=round_no, agent_json=agent_json),
    )
