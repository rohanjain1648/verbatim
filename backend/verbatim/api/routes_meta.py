"""Meta API (Task 21): cost meter, card trace, and thinking-time telemetry.

The money figure is always `"€0.00"`: Verbatim runs on free tiers and open-weight models only.
"""

from collections import defaultdict
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, col, select

from verbatim import db
from verbatim.models import Challenge, EvidenceCard, Interview, Project, RunLog, UiEvent

router = APIRouter()
SessionDep = Annotated[Session, Depends(db.get_session)]

EUROS = "€0.00"
SCREENS = (
    "hypotheses",
    "script",
    "interviews",
    "board",
    "verdict",
    "decision",
    "actions",
    "report",
)
JUDGMENT_SCREENS = {"verdict", "decision"}
GRUNT_SCREENS = {"interviews", "board"}
UNPAIRED_CAP_S = 600.0
TRACE_STEPS = ("extract", "second_opinion", "challenge")


class TelemetryIn(BaseModel):
    project_id: int
    screen: str
    event: str
    at: datetime | float | int | None = None


def _as_datetime(value: datetime | float | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=UTC)
    return value if value.tzinfo else value.replace(tzinfo=UTC)


@router.get("/api/projects/{project_id:int}/cost")
def get_cost(project_id: int, session: SessionDep) -> dict[str, Any]:
    if session.get(Project, project_id) is None:
        raise HTTPException(404, "Project not found")
    interviews = [
        iv.id or 0
        for iv in session.exec(select(Interview).where(Interview.project_id == project_id))
    ]
    rows = session.exec(
        select(RunLog).where(
            (RunLog.project_id == project_id)
            | col(RunLog.interview_id).in_(interviews or [-1])
        )
    ).all()
    by_step: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    by_model: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    tokens_in = tokens_out = cache_hits = fallbacks = 0
    for r in rows:
        total = r.tokens_in + r.tokens_out
        tokens_in += r.tokens_in
        tokens_out += r.tokens_out
        cache_hits += int(bool(r.cache_hit))
        fallbacks += int(bool(r.fallback_from))
        by_step[r.step][0] += total
        by_step[r.step][1] += 1
        by_model[(r.provider, r.model)][0] += total
        by_model[(r.provider, r.model)][1] += 1
    return {
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "calls": len(rows),
        "cache_hits": cache_hits,
        "euros": EUROS,
        "by_step": [
            {"step": s, "tokens": t, "calls": c} for s, (t, c) in sorted(by_step.items())
        ],
        "by_model": [
            {"provider": p, "model": m, "tokens": t, "calls": c}
            for (p, m), (t, c) in sorted(by_model.items())
        ],
        "fallbacks": fallbacks,
    }


@router.get("/api/cards/{card_id:int}/trace")
def get_trace(card_id: int, session: SessionDep) -> dict[str, Any]:
    card = session.get(EvidenceCard, card_id)
    if card is None:
        raise HTTPException(404, "Card not found")
    steps = ["extract", "second_opinion"]
    if session.exec(select(Challenge).where(Challenge.card_id == card_id)).first() is not None:
        steps.append("challenge")
    runs = session.exec(
        select(RunLog)
        .where(RunLog.interview_id == card.interview_id, col(RunLog.step).in_(steps))
        .order_by(col(RunLog.id))
    ).all()
    return {
        "card_id": card_id,
        "model": card.model,
        "prompt_version": card.prompt_version,
        "runs": [
            {
                "id": r.id,
                "step": r.step,
                "provider": r.provider,
                "model": r.model,
                "prompt_version": r.prompt_version,
                "tokens_in": r.tokens_in,
                "tokens_out": r.tokens_out,
                "latency_ms": r.latency_ms,
                "cache_hit": r.cache_hit,
                "fallback_from": r.fallback_from,
            }
            for r in runs
        ],
    }


@router.post("/api/telemetry")
def post_telemetry(body: TelemetryIn, session: SessionDep) -> dict[str, Any]:
    if body.screen not in SCREENS:
        raise HTTPException(422, f"Screen must be one of: {', '.join(SCREENS)}")
    if body.event not in ("enter", "leave"):
        raise HTTPException(422, "Event must be enter or leave")
    row = UiEvent(
        project_id=body.project_id,
        screen=body.screen,
        event=body.event,
        at=_as_datetime(body.at),
    )
    session.add(row)
    session.commit()
    return {"ok": True}


@router.get("/api/projects/{project_id:int}/thinking-time")
def get_thinking_time(project_id: int, session: SessionDep) -> dict[str, Any]:
    events = session.exec(
        select(UiEvent)
        .where(UiEvent.project_id == project_id)
        .order_by(col(UiEvent.at), col(UiEvent.id))
    ).all()
    open_enter: dict[str, datetime] = {}
    per_screen: dict[str, float] = defaultdict(float)
    for ev in sorted(events, key=lambda e: (_as_datetime(e.at), e.id or 0)):
        at = _as_datetime(ev.at)
        if ev.event == "enter":
            if ev.screen in open_enter:
                per_screen[ev.screen] += min(
                    UNPAIRED_CAP_S, max(0.0, (at - open_enter[ev.screen]).total_seconds())
                )
            open_enter[ev.screen] = at
        elif ev.event == "leave" and ev.screen in open_enter:
            start = open_enter.pop(ev.screen)
            per_screen[ev.screen] += max(0.0, (at - start).total_seconds())
    for screen in open_enter:
        per_screen[screen] += UNPAIRED_CAP_S
    judgment_s = round(sum(per_screen[s] for s in JUDGMENT_SCREENS))
    grunt_s = round(sum(per_screen[s] for s in GRUNT_SCREENS))
    total = judgment_s + grunt_s
    return {
        "judgment_s": judgment_s,
        "grunt_s": grunt_s,
        "share": round(judgment_s / total, 4) if total else 0,
    }
