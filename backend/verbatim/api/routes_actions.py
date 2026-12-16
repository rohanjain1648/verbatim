"""Actions and approval-queue API (spec 4 step 11, Task 19, plus Task 20's report share).

Nothing in this app ever sends an email or publishes a page. An external action sits in `Action`
with `status="pending"` until the founder approves it, and `GET /api/actions/{id}/export`
refuses to hand anything out until then. Email drafts are re-identified locally on display and on
export. Report shares are checked for leaked personal data by Task 20's `export_report_action`.
"""

from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from langgraph.graph.state import CompiledStateGraph
from sqlmodel import Session, col, select

from verbatim import db
from verbatim.api.deps import get_llm_client, get_next_steps_graph
from verbatim.config import Settings, get_settings
from verbatim.judgment.tripwires import current_decision
from verbatim.llm.client import LlmClient, LlmError, LlmUnavailableError
from verbatim.models import Action, Project
from verbatim.pipeline.next_steps_graph import (
    NextStepsContext,
    next_steps_config,
    next_steps_thread_id,
)
from verbatim.pipeline.service import display_text, pii_map

router = APIRouter()

SessionDep = Annotated[Session, Depends(db.get_session)]
ClientDep = Annotated[LlmClient, Depends(get_llm_client)]
GraphDep = Annotated[CompiledStateGraph, Depends(get_next_steps_graph)]
SettingsDep = Annotated[Settings, Depends(get_settings)]

APPROVE_FIRST = "Approve this action first"
DECIDE_FIRST = "Make a decision first"


def _action(session: Session, action_id: int) -> Action:
    action = session.get(Action, action_id)
    if action is None:
        raise HTTPException(404, "Action not found")
    return action


def action_json(session: Session, action: Action) -> dict[str, Any]:
    payload = dict(action.payload or {})
    if action.kind == "email_draft":
        iid = payload.get("interview_id") or 0
        mapping = pii_map(session, iid)
        payload["subject"] = display_text(payload.get("subject", ""), mapping)
        payload["body"] = display_text(payload.get("body", ""), mapping)
    return {
        "id": action.id,
        "kind": action.kind,
        "status": action.status,
        "decided_at": action.decided_at.isoformat() if action.decided_at else None,
        "payload": payload,
    }


@router.post("/api/projects/{project_id:int}/next-steps")
def start_next_steps(
    project_id: int,
    request: Request,
    session: SessionDep,
    graph: GraphDep,
    client: ClientDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    if session.get(Project, project_id) is None:
        raise HTTPException(404, "Project not found")
    if current_decision(session, project_id) is None:
        raise HTTPException(409, DECIDE_FIRST)
    graph.checkpointer.delete_thread(next_steps_thread_id(project_id))  # type: ignore[union-attr]
    ctx = NextStepsContext(client=client, engine=db.engine_for_request(request), settings=settings)
    try:
        out = graph.invoke({"project_id": project_id}, next_steps_config(project_id), context=ctx)
    except LlmUnavailableError:
        raise HTTPException(503, "Next-steps planning is unavailable right now") from None
    except LlmError:
        raise HTTPException(502, "Next-steps planning could not read the model's answer") from None
    actions = [
        action_json(session, _action(session, aid)) for aid in (out.get("action_ids") or [])
    ]
    return {"plan": out.get("plan"), "actions": actions}


@router.get("/api/projects/{project_id:int}/actions")
def list_actions(project_id: int, session: SessionDep) -> list[dict[str, Any]]:
    if session.get(Project, project_id) is None:
        raise HTTPException(404, "Project not found")
    rows = session.exec(select(Action).order_by(col(Action.id))).all()
    return [
        action_json(session, a)
        for a in rows
        if (a.payload or {}).get("project_id") == project_id
    ]


@router.post("/api/actions/{action_id:int}/approve")
def approve_action(action_id: int, session: SessionDep) -> dict[str, Any]:
    action = _action(session, action_id)
    action.status = "approved"
    action.decided_at = datetime.now(UTC)
    session.add(action)
    session.commit()
    session.refresh(action)
    return action_json(session, action)


@router.post("/api/actions/{action_id:int}/reject")
def reject_action(action_id: int, session: SessionDep) -> dict[str, Any]:
    action = _action(session, action_id)
    action.status = "rejected"
    action.decided_at = datetime.now(UTC)
    session.add(action)
    session.commit()
    session.refresh(action)
    return action_json(session, action)


def _export_email(session: Session, action: Action, fmt: str) -> Response | dict[str, Any]:
    payload = action.payload or {}
    mapping = pii_map(session, payload.get("interview_id") or 0)
    subject = display_text(payload.get("subject", ""), mapping)
    body = display_text(payload.get("body", ""), mapping)
    if fmt == "mailto":
        url = f"mailto:?subject={quote(subject)}&body={quote(body)}"
        return {"format": "mailto", "url": url, "subject": subject, "body": body}
    if fmt != "eml":
        raise HTTPException(422, "Format must be eml or mailto")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["X-Unsent"] = "1"
    msg.set_content(body)
    return Response(
        content=msg.as_bytes(),
        media_type="message/rfc822",
        headers={"Content-Disposition": f'attachment; filename="followup-{action.id}.eml"'},
    )


@router.get("/api/actions/{action_id:int}/export", response_model=None)
def export_action(
    action_id: int, session: SessionDep, format: str = "eml"
) -> Any:
    action = _action(session, action_id)
    if action.status not in ("approved", "exported"):
        raise HTTPException(409, APPROVE_FIRST)
    if action.kind == "share_report":
        from verbatim.api.routes_report import export_report_action

        response = export_report_action(session, action, format)
    else:
        response = _export_email(session, action, format)
    action.status = "exported"
    session.add(action)
    session.commit()
    return response
