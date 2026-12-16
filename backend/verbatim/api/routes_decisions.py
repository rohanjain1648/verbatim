"""Decisions API (Task 18)."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from verbatim import db
from verbatim.judgment import tripwires
from verbatim.models import Decision, Hypothesis, Project

router = APIRouter()
SessionDep = Annotated[Session, Depends(db.get_session)]


class TripwireIn(BaseModel):
    hypothesis_id: int
    stance: str
    min_level: int
    text: str = ""


class DecisionIn(BaseModel):
    choice: str
    rationale: str = ""
    tripwires: list[TripwireIn] = Field(default_factory=list)


def decision_json(decision: Decision, session: Session) -> dict[str, Any]:
    codes = {
        h.id or 0: h.code
        for h in session.exec(select(Hypothesis).where(Hypothesis.project_id == decision.project_id))
    }
    return {
        "id": decision.id,
        "choice": decision.choice,
        "rationale": decision.rationale,
        "at": decision.at.isoformat(),
        "status": decision.status,
        "tripwires": [
            {**tw, "hypothesis_code": codes.get(tw["hypothesis_id"])} for tw in decision.tripwires
        ],
    }


@router.post("/api/projects/{project_id:int}/decisions")
def create_decision(project_id: int, body: DecisionIn, session: SessionDep) -> dict[str, Any]:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Project not found")
    own = {h.id for h in session.exec(select(Hypothesis).where(Hypothesis.project_id == project_id))}
    if any(tw.hypothesis_id not in own for tw in body.tripwires):
        raise HTTPException(422, "A tripwire names a hypothesis outside this project")
    try:
        decision = tripwires.make_decision(
            session, project_id, body.choice, body.rationale, [t.model_dump() for t in body.tripwires]
        )
    except tripwires.DecisionError as exc:
        raise HTTPException(422, str(exc)) from None
    session.commit()
    session.refresh(decision)
    return decision_json(decision, session)


@router.get("/api/projects/{project_id:int}/decision")
def get_decision(project_id: int, session: SessionDep) -> dict[str, Any] | None:
    if session.get(Project, project_id) is None:
        raise HTTPException(404, "Project not found")
    decision = tripwires.current_decision(session, project_id)
    return decision_json(decision, session) if decision else None


@router.get("/api/projects/{project_id:int}/decisions")
def decision_history(project_id: int, session: SessionDep) -> list[dict[str, Any]]:
    rows = session.exec(
        select(Decision).where(Decision.project_id == project_id).order_by(col(Decision.id))
    ).all()
    return [decision_json(d, session) for d in rows]
