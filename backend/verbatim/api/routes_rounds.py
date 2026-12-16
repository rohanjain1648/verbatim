"""Verdict rounds API (spec 4 steps 8-9): the blind call, the reveal, Steelman the No, the final.

The server enforces the order. Until the founder's blind call is stored, `GET /api/rounds/{id}`
has no agent fields at all (not null: absent). Supported cannot be the final call without a
written answer to the Steelman. Edits made after the reveal never change a round: its agent
verdict and its "with your edits" verdict were frozen at the blind call.
"""

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command
from pydantic import BaseModel
from sqlmodel import Session, col, select

from verbatim import db
from verbatim.api.deps import get_llm_client, get_round_graph
from verbatim.config import Settings, get_settings
from verbatim.domain import Verdict
from verbatim.judgment.service import project_bias_notes
from verbatim.llm.client import LlmClient
from verbatim.models import EvidenceCard, Hypothesis, VerdictRound
from verbatim.pipeline.round_graph import RoundContext, round_config, round_thread_id

router = APIRouter()

SessionDep = Annotated[Session, Depends(db.get_session)]
ClientDep = Annotated[LlmClient, Depends(get_llm_client)]
GraphDep = Annotated[CompiledStateGraph, Depends(get_round_graph)]
SettingsDep = Annotated[Settings, Depends(get_settings)]

STEELMAN_GATE = "Answer the Steelman the No before marking this Supported"
VERDICT_LABELS = [v.value for v in Verdict]


class CallIn(BaseModel):
    verdict: str
    confidence: int


class FinalIn(CallIn):
    steelman_response: str | None = None


def _check_call(body: CallIn) -> None:
    if body.verdict not in VERDICT_LABELS:
        raise HTTPException(422, f"Verdict must be one of: {', '.join(VERDICT_LABELS)}")
    if not 0 <= body.confidence <= 100:
        raise HTTPException(422, "Confidence must be between 0 and 100")


def _round(session: Session, round_id: int) -> VerdictRound:
    row = session.get(VerdictRound, round_id)
    if row is None:
        raise HTTPException(404, "Round not found")
    return row


def _ctx(request: Request, client: LlmClient, settings: Settings) -> RoundContext:
    return RoundContext(client=client, engine=db.engine_for_request(request), settings=settings)


def _round_json(session: Session, row: VerdictRound) -> dict[str, Any]:
    hypothesis = session.get(Hypothesis, row.hypothesis_id)
    assert hypothesis is not None
    body: dict[str, Any] = {
        "id": row.id,
        "hypothesis_id": row.hypothesis_id,
        "hypothesis_code": hypothesis.code,
        "round_no": row.round_no,
        "status": row.status,
        "founder_blind": row.founder_blind_json,
    }
    if row.status not in ("revealed", "final"):
        return body  # nothing from the agent leaves the server before the blind call
    assert row.agent_json is not None
    agent = dict(row.agent_json)
    narrative = agent.pop("narrative", "")
    notes = [
        {"kind": n.kind, "text": n.text, "evidence": n.evidence}
        for n in project_bias_notes(session, hypothesis.project_id, get_settings().t)
        if n.hypothesis_code == hypothesis.code
    ]
    blind = (row.founder_blind_json or {}).get("verdict")
    body.update(
        agent=agent,
        with_edits=row.with_edits_json,
        narrative=narrative,
        steelman=row.steelman_json,
        excluded_by_founder=agent.get("excluded_by_founder"),
        bias_notes=notes,
        disagreement=blind != agent.get("verdict"),
        snapshot_at=row.snapshot_at.isoformat() if row.snapshot_at else None,
        founder_final=row.founder_final_json,
        founder_response=row.founder_response,
    )
    return body


@router.get("/api/hypotheses/{hypothesis_id:int}/rounds")
def list_rounds(hypothesis_id: int, session: SessionDep) -> list[dict[str, Any]]:
    if session.get(Hypothesis, hypothesis_id) is None:
        raise HTTPException(404, "Hypothesis not found")
    rows = session.exec(
        select(VerdictRound)
        .where(VerdictRound.hypothesis_id == hypothesis_id)
        .order_by(col(VerdictRound.round_no))
    ).all()
    return [{"id": r.id, "round_no": r.round_no, "status": r.status} for r in rows]


@router.post("/api/hypotheses/{hypothesis_id:int}/rounds")
def start_round(
    hypothesis_id: int,
    request: Request,
    session: SessionDep,
    graph: GraphDep,
    client: ClientDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    hypothesis = session.get(Hypothesis, hypothesis_id)
    if hypothesis is None:
        raise HTTPException(404, "Hypothesis not found")
    last = session.exec(
        select(VerdictRound)
        .where(VerdictRound.hypothesis_id == hypothesis_id)
        .order_by(col(VerdictRound.round_no).desc())
        .limit(1)
    ).first()
    if last is not None and last.status != "final":
        return {"round_id": last.id, "status": last.status}  # one open round at a time
    row = VerdictRound(
        hypothesis_id=hypothesis_id,
        round_no=(last.round_no if last else 0) + 1,
        status="awaiting_blind",
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    row.thread_id = round_thread_id(row.id or 0)
    hypothesis.new_evidence = False
    session.add_all([row, hypothesis])
    session.commit()
    graph.invoke({"round_id": row.id}, round_config(row.id or 0), context=_ctx(request, client, settings))
    return {"round_id": row.id, "status": row.status}


@router.get("/api/rounds/{round_id:int}")
def get_round(round_id: int, session: SessionDep) -> dict[str, Any]:
    return _round_json(session, _round(session, round_id))


@router.post("/api/rounds/{round_id:int}/blind")
def blind_call(
    round_id: int,
    body: CallIn,
    request: Request,
    session: SessionDep,
    graph: GraphDep,
    client: ClientDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    row = _round(session, round_id)
    _check_call(body)
    if row.status != "awaiting_blind":
        raise HTTPException(409, "The blind call for this round is already locked in")
    graph.invoke(
        Command(resume={"verdict": body.verdict, "confidence": body.confidence}),
        round_config(round_id),
        context=_ctx(request, client, settings),
    )
    session.refresh(row)
    return _round_json(session, row)


@router.post("/api/rounds/{round_id:int}/final")
def final_call(
    round_id: int,
    body: FinalIn,
    request: Request,
    session: SessionDep,
    graph: GraphDep,
    client: ClientDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    row = _round(session, round_id)
    _check_call(body)
    if row.status != "revealed":
        raise HTTPException(409, "Lock in your blind call first" if row.status == "awaiting_blind"
                            else "This round is already final")
    if body.verdict == Verdict.SUPPORTED.value and not (body.steelman_response or "").strip():
        raise HTTPException(422, STEELMAN_GATE)  # the graph stays interrupted
    graph.invoke(
        Command(resume={
            "verdict": body.verdict,
            "confidence": body.confidence,
            "steelman_response": body.steelman_response,
        }),
        round_config(round_id),
        context=_ctx(request, client, settings),
    )
    session.refresh(row)
    return _round_json(session, row)


@router.get("/api/rounds/{round_id:int}/since")
def changes_since(round_id: int, session: SessionDep) -> list[dict[str, Any]]:
    """Card changes made after this round's snapshot (the round itself never changes)."""
    row = _round(session, round_id)
    if row.status not in ("revealed", "final"):
        raise HTTPException(409, "Nothing is frozen until the blind call")
    hypothesis = session.get(Hypothesis, row.hypothesis_id)
    assert hypothesis is not None
    snapshot = row.snapshot_at if row.snapshot_at.tzinfo else row.snapshot_at.replace(tzinfo=UTC)
    from verbatim.models import Interview

    cards = session.exec(
        select(EvidenceCard)
        .join(Interview, col(EvidenceCard.interview_id) == col(Interview.id))
        .where(Interview.project_id == hypothesis.project_id)
    ).all()
    changes = []
    for card in cards:
        for edit in card.edits:
            at = datetime.fromisoformat(edit["at"]) if edit.get("at") else None
            if at is not None and at > snapshot:
                changes.append({"card_id": card.id, "at": edit["at"], "action": edit["action"],
                                "reason": edit.get("reason")})
    return sorted(changes, key=lambda c: c["at"])
