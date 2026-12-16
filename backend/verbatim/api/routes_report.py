"""Report API (Task 20): preview the report, queue a share action, PII-check the export."""

from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlmodel import Session, col, select

from verbatim import db
from verbatim.api.routes_actions import action_json
from verbatim.models import Action, Interview, PiiMap, Project
from verbatim.privacy.pseudonymize import find_pii
from verbatim.report.build import build_report, render_html, render_markdown

router = APIRouter()
SessionDep = Annotated[Session, Depends(db.get_session)]


def _known_originals(session: Session, project_id: int) -> list[str]:
    rows = session.exec(
        select(PiiMap)
        .join(Interview, col(PiiMap.interview_id) == col(Interview.id))
        .where(Interview.project_id == project_id)
    ).all()
    return [r.original for r in rows]


def export_report_action(session: Session, action: Action, fmt: str) -> Response:
    if fmt not in ("md", "html"):
        raise HTTPException(422, "Format must be md or html")
    project_id = int((action.payload or {}).get("project_id") or 0)
    if session.get(Project, project_id) is None:
        raise HTTPException(404, "Project not found")
    report = build_report(session, project_id)
    rendered = render_markdown(report) if fmt == "md" else render_html(report)
    entities = find_pii(rendered, "en", extra_terms=_known_originals(session, project_id))
    if entities:
        raise HTTPException(
            409, {"detail": "Personal data found in report", "entities": entities}
        )
    media = "text/markdown; charset=utf-8" if fmt == "md" else "text/html; charset=utf-8"
    return Response(
        content=rendered,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="report-{project_id}.{fmt}"'},
    )


@router.get("/api/projects/{project_id:int}/report")
def get_report(project_id: int, session: SessionDep) -> dict[str, Any]:
    if session.get(Project, project_id) is None:
        raise HTTPException(404, "Project not found")
    report = build_report(session, project_id)
    return {
        **asdict(report),
        "markdown": render_markdown(report),
    }


@router.post("/api/projects/{project_id:int}/share")
def create_share(project_id: int, session: SessionDep) -> dict[str, Any]:
    if session.get(Project, project_id) is None:
        raise HTTPException(404, "Project not found")
    action = Action(kind="share_report", payload={"project_id": project_id}, status="pending")
    session.add(action)
    session.commit()
    session.refresh(action)
    return action_json(session, action)
