"""The next-steps graph (spec 4 step 11): plan -> draft -> create_actions -> await_approval.

Each drafted email becomes a pending `Action(kind="email_draft")` in the database, and the graph
pauses at `await_approval`. Nothing is ever sent: the API exports an approved draft when the
founder asks for it.
"""

from dataclasses import asdict, dataclass
from typing import Any, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.types import interrupt
from sqlalchemy import Engine
from sqlmodel import Session, col, select

from verbatim.config import Settings
from verbatim.domain import CardStatus
from verbatim.evidence.extract import HypothesisBrief
from verbatim.judgment import verdict as verdict_engine
from verbatim.models import Action, EvidenceCard, Hypothesis, Interview, Project
from verbatim.planning.followup_emails import InterviewSummary, draft_followups
from verbatim.planning.next_interview import gaps, next_interview_plan


class NextStepsState(TypedDict, total=False):
    project_id: int
    plan: dict[str, Any]
    drafts: list[dict[str, Any]]
    action_ids: list[int]


@dataclass
class NextStepsContext:
    client: Any
    engine: Engine
    settings: Settings


def next_steps_thread_id(project_id: int) -> str:
    return f"next-steps-{project_id}"


def next_steps_config(project_id: int) -> dict[str, Any]:
    return {"configurable": {"thread_id": next_steps_thread_id(project_id)}}


def plan_node(state: NextStepsState, runtime: Runtime[NextStepsContext]) -> dict[str, Any]:
    ctx = runtime.context
    pid = state["project_id"]
    with Session(ctx.engine) as session:
        project = session.get(Project, pid)
        assert project is not None
        hypotheses = session.exec(
            select(Hypothesis).where(Hypothesis.project_id == pid).order_by(col(Hypothesis.id))
        ).all()
        views = verdict_engine.load_card_views(session, pid)
        metas = verdict_engine.load_interview_metas(session, pid)
        t = ctx.settings.t
        by_code = {
            h.code: verdict_engine.compute_verdict(views, metas, h.id or 0, h.k_threshold, t)
            for h in hypotheses
        }
        g = gaps(by_code, metas, project.segments)
        briefs = [HypothesisBrief(h.code, h.statement, h.type) for h in hypotheses]
        plan = next_interview_plan(
            ctx.client, g, briefs, privacy_mode=project.privacy_mode
        )
        return {"plan": {**asdict(plan), "gaps": asdict(g)}}


def draft_node(state: NextStepsState, runtime: Runtime[NextStepsContext]) -> dict[str, Any]:
    ctx = runtime.context
    pid = state["project_id"]
    who = (state.get("plan") or {}).get("who") or []
    referral_profile = who[0] if who else ""
    with Session(ctx.engine) as session:
        project = session.get(Project, pid)
        assert project is not None
        interviews = session.exec(
            select(Interview)
            .where(Interview.project_id == pid, Interview.status == "done")
            .order_by(col(Interview.id))
        ).all()
        summaries = []
        for iv in interviews:
            cards = session.exec(
                select(EvidenceCard)
                .where(
                    EvidenceCard.interview_id == iv.id,
                    EvidenceCard.founder_status != CardStatus.REJECTED.value,
                )
                .order_by(col(EvidenceCard.level).desc())
            ).all()
            highlights = [c.quote for c in cards[:2]]
            summaries.append(
                InterviewSummary(
                    id=iv.id or 0,
                    pseudonym=iv.pseudonym,
                    language=iv.language,
                    highlights=highlights,
                    referral_profile=referral_profile,
                    kind="referral" if referral_profile else "thank_you",
                )
            )
        drafts = draft_followups(ctx.client, summaries, privacy_mode=project.privacy_mode)
        return {"drafts": [asdict(d) for d in drafts]}


def create_actions_node(
    state: NextStepsState, runtime: Runtime[NextStepsContext]
) -> dict[str, Any]:
    pid = state["project_id"]
    ids: list[int] = []
    with Session(runtime.context.engine) as session:
        for d in state.get("drafts") or []:
            action = Action(
                kind="email_draft",
                payload={
                    "project_id": pid,
                    "interview_id": d["interview_id"],
                    "subject": d["subject"],
                    "body": d["body"],
                },
                status="pending",
            )
            session.add(action)
            session.flush()
            ids.append(action.id or 0)
        session.commit()
    return {"action_ids": ids}


def await_approval_node(
    state: NextStepsState, runtime: Runtime[NextStepsContext]
) -> dict[str, Any]:
    interrupt({"kind": "action_approval", "action_ids": state.get("action_ids", [])})
    return {}


def build_next_steps_graph(checkpointer: SqliteSaver) -> CompiledStateGraph:
    g = StateGraph(NextStepsState, context_schema=NextStepsContext)
    for name, fn in [
        ("plan", plan_node), ("draft", draft_node),
        ("create_actions", create_actions_node), ("await_approval", await_approval_node),
    ]:  # fmt: skip
        g.add_node(name, fn)
    g.add_edge(START, "plan")
    g.add_edge("plan", "draft")
    g.add_edge("draft", "create_actions")
    g.add_edge("create_actions", "await_approval")
    g.add_edge("await_approval", END)
    return g.compile(checkpointer=checkpointer)
