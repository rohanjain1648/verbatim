"""Projects and hypotheses API (spec 4 step 2): pre-register hypotheses, lock them, lint them.

A project holds one to seven hypotheses (codes H1..H7, in creation order). They lock when the
first interview finishes (`hypotheses.service`); an edit after that is saved as a new version.
The lint is advice only: nothing it returns is ever written to a hypothesis.

Importing `hypotheses.service` registers the lock as the first post-process hook of the
per-interview graph, so this module is what wires the lock into the running app.
"""

from typing import Annotated, Any, get_args

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from verbatim import db
from verbatim.api.deps import get_llm_client
from verbatim.hypotheses import service
from verbatim.hypotheses.lint import lint_hypothesis
from verbatim.llm.client import LlmClient, LlmError, LlmUnavailableError
from verbatim.llm.providers import PrivacyMode
from verbatim.models import Hypothesis, Project

router = APIRouter()

PRIVACY_MODES = get_args(PrivacyMode)
SessionDep = Annotated[Session, Depends(db.get_session)]
ClientDep = Annotated[LlmClient, Depends(get_llm_client)]


class ProjectIn(BaseModel):
    name: str
    idea: str = ""
    segments: list[str] = Field(default_factory=list)
    interviewer_name: str | None = None
    privacy_mode: str = "standard"


class HypothesisIn(BaseModel):
    statement: str
    type: str
    k_threshold: int = 3
    falsify_text: str = ""
    prior_confidence: int = 50


class HypothesisPatch(BaseModel):
    """Only these fields can change; anything else in the body (version, locked_at...) is ignored."""

    statement: str | None = None
    type: str | None = None
    k_threshold: int | None = None
    falsify_text: str | None = None
    prior_confidence: int | None = None


# ------------------------------------------------------------------ helpers


def _project(session: Session, project_id: int) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Project not found")
    return project


def _hypothesis(session: Session, hypothesis_id: int) -> Hypothesis:
    hypothesis = session.get(Hypothesis, hypothesis_id)
    if hypothesis is None:
        raise HTTPException(404, "Hypothesis not found")
    return hypothesis


# ------------------------------------------------------------------ projects


@router.post("/api/projects")
def create_project(body: ProjectIn, session: SessionDep) -> dict[str, Any]:
    name = body.name.strip()
    if not name:
        raise HTTPException(422, "Name is required")
    if body.privacy_mode not in PRIVACY_MODES:
        raise HTTPException(422, "Privacy mode must be standard or sensitive")
    project = Project(
        name=name,
        idea=body.idea.strip(),
        segments=[s.strip() for s in body.segments if s.strip()],
        interviewer_name=(body.interviewer_name or "").strip() or None,
        privacy_mode=body.privacy_mode,
    )
    session.add(project)
    session.commit()
    session.refresh(project)
    return project.model_dump()


@router.get("/api/projects")
def list_projects(session: SessionDep) -> list[dict[str, Any]]:
    projects = session.exec(select(Project).order_by(col(Project.id))).all()
    return [p.model_dump() for p in projects]


# ------------------------------------------------------------------ hypotheses


@router.post("/api/projects/{project_id}/hypotheses")
def create_hypothesis(project_id: int, body: HypothesisIn, session: SessionDep) -> dict[str, Any]:
    _project(session, project_id)
    try:
        hypothesis = service.add_hypothesis(session, project_id, body.model_dump())
    except service.HypothesisError as exc:
        raise HTTPException(422, str(exc)) from None
    session.commit()
    session.refresh(hypothesis)
    return hypothesis.model_dump()


@router.get("/api/projects/{project_id}/hypotheses")
def list_hypotheses(project_id: int, session: SessionDep) -> list[dict[str, Any]]:
    _project(session, project_id)
    return [h.model_dump() for h in service.project_hypotheses(session, project_id)]


@router.get("/api/hypotheses/{hypothesis_id}")
def get_hypothesis(hypothesis_id: int, session: SessionDep) -> dict[str, Any]:
    return _hypothesis(session, hypothesis_id).model_dump()


@router.patch("/api/hypotheses/{hypothesis_id}")
def patch_hypothesis(
    hypothesis_id: int, body: HypothesisPatch, session: SessionDep
) -> dict[str, Any]:
    hypothesis = _hypothesis(session, hypothesis_id)
    try:
        service.edit_hypothesis(session, hypothesis, body.model_dump(exclude_none=True))
    except service.HypothesisError as exc:
        raise HTTPException(422, str(exc)) from None
    session.commit()
    session.refresh(hypothesis)
    return hypothesis.model_dump()


@router.post("/api/hypotheses/{hypothesis_id}/lint")
def lint(hypothesis_id: int, session: SessionDep, client: ClientDep) -> dict[str, Any]:
    hypothesis = _hypothesis(session, hypothesis_id)
    project = _project(session, hypothesis.project_id)
    try:
        suggestions = lint_hypothesis(client, hypothesis, project.privacy_mode)
    except LlmUnavailableError:
        raise HTTPException(503, "Lint is unavailable right now") from None
    except LlmError:
        raise HTTPException(502, "Lint could not read the model's answer") from None
    return {"suggestions": suggestions}
