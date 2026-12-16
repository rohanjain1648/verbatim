"""Coaching API (spec 4 step 3): lint the founder's script, read an interview's coaching notes.

The script lint is advice only: nothing it returns is stored. The notes are written when an
interview finishes (`coaching.service.run_coaching`, a post-process hook); the database holds
pseudonymised text only, so what this module shows is re-identified with the interview's PiiMap,
locally, and never goes to a model.

Importing `coaching.service` registers `run_coaching` as a post-process hook of the per-interview
graph, so this module is what wires coaching into the running app.
"""

from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session

from verbatim import db
from verbatim.api.deps import get_llm_client
from verbatim.coaching import service
from verbatim.coaching.questions import ScriptTooLong, lint_script
from verbatim.llm.client import LlmClient, LlmError, LlmUnavailableError
from verbatim.models import Interview, Project
from verbatim.pipeline.service import display_text, pii_map

router = APIRouter()

SessionDep = Annotated[Session, Depends(db.get_session)]
ClientDep = Annotated[LlmClient, Depends(get_llm_client)]


class ScriptIn(BaseModel):
    script: str


@router.post("/api/projects/{project_id}/lint-script")
def lint_founder_script(
    project_id: int, body: ScriptIn, session: SessionDep, client: ClientDep
) -> dict[str, Any]:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Project not found")
    if not body.script.strip():
        raise HTTPException(422, "Script is required")
    try:
        flags = lint_script(client, body.script, privacy_mode=project.privacy_mode)
    except ScriptTooLong as exc:
        raise HTTPException(422, str(exc)) from None
    except LlmUnavailableError:
        raise HTTPException(503, "Script lint is unavailable right now") from None
    except LlmError:
        raise HTTPException(502, "Script lint could not read the model's answer") from None
    return {"flags": [asdict(flag) for flag in flags]}


@router.get("/api/interviews/{interview_id}/coaching")
def get_coaching(interview_id: int, session: SessionDep) -> list[dict[str, Any]]:
    if session.get(Interview, interview_id) is None:
        raise HTTPException(404, "Interview not found")
    mapping = pii_map(session, interview_id)
    return [
        {
            "id": note.id,
            "kind": note.kind,
            "turn_ids": note.turn_ids,
            "quote": display_text(note.quote, mapping),
            "suggestion": display_text(note.suggestion, mapping),
        }
        for note in service.list_notes(session, interview_id)
    ]
