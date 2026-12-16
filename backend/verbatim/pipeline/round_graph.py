"""The verdict round graph (spec 4 steps 8-9): blind call -> reveal -> Steelman the No -> final.

    await_blind (interrupt) -> snapshot -> narrate -> await_final (interrupt) -> finalize

The graph's thread is `round-{id}`. The database row (`VerdictRound`) is the record: the nodes
write it, the API reads it. `snapshot` freezes the agent's verdict (model grades) and the
verdict with the founder's edits at the moment of the blind call; nothing done to a card later
touches them. Nothing about the agent is written before the founder's blind call is stored, and
the model prompts never see the founder's call, confidence or edits.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.types import interrupt
from sqlalchemy import Engine
from sqlmodel import Session, col, select

from verbatim.config import Settings
from verbatim.domain import Level, Stance
from verbatim.evidence.extract import HypothesisBrief
from verbatim.judgment import verdict as verdict_engine
from verbatim.judgment.narrative import PromptCard, write_narrative, write_steelman
from verbatim.judgment.verdict import VerdictFacts
from verbatim.models import EvidenceCard, Hypothesis, Interview, Project, VerdictRound


class RoundState(TypedDict, total=False):
    round_id: int


@dataclass
class RoundContext:
    """Run-time resources of the nodes. Never checkpointed (it holds the client)."""

    client: Any
    engine: Engine
    settings: Settings


def round_thread_id(round_id: int) -> str:
    return f"round-{round_id}"


def round_config(round_id: int) -> dict[str, Any]:
    return {"configurable": {"thread_id": round_thread_id(round_id)}}


def facts_json(facts: VerdictFacts, k: int) -> dict[str, Any]:
    """A `VerdictFacts` as stored on the round (the `verdict` key is read by the badge hook)."""
    return {
        "verdict": facts.verdict.value,
        "S": facts.S,
        "C": facts.C,
        "n_strong_pos": facts.n_strong_pos,
        "n_strong_neg": facts.n_strong_neg,
        "n_interviews_total": facts.n_interviews_total,
        "n_counted_cards": facts.n_counted_cards,
        "warnings": list(facts.warnings),
        "cited_card_ids": list(facts.cited_card_ids),
        "excluded_by_founder": dict(facts.excluded_by_founder),
        "k": k,
    }


def facts_from_json(data: dict[str, Any]) -> VerdictFacts:
    from verbatim.domain import Verdict

    return VerdictFacts(
        verdict=Verdict(data["verdict"]),
        S=data["S"],
        C=data["C"],
        n_strong_pos=data["n_strong_pos"],
        n_strong_neg=data["n_strong_neg"],
        n_interviews_total=data["n_interviews_total"],
        warnings=list(data["warnings"]),
        cited_card_ids=list(data["cited_card_ids"]),
        excluded_by_founder=dict(data["excluded_by_founder"]),
        n_counted_cards=data.get("n_counted_cards", 0),
    )


def _utcnow() -> datetime:
    return datetime.now(UTC)


# ------------------------------------------------------------------ nodes


def await_blind(state: RoundState, runtime: Runtime[RoundContext]) -> dict[str, Any]:
    blind = interrupt({"kind": "blind_call"})
    with Session(runtime.context.engine) as session:
        row = session.get(VerdictRound, state["round_id"])
        assert row is not None
        row.founder_blind_json = {"verdict": blind["verdict"], "confidence": blind["confidence"]}
        session.add(row)
        session.commit()
    return {}


def snapshot(state: RoundState, runtime: Runtime[RoundContext]) -> dict[str, Any]:
    ctx = runtime.context
    with Session(ctx.engine) as session:
        row = session.get(VerdictRound, state["round_id"])
        assert row is not None
        hypothesis = session.get(Hypothesis, row.hypothesis_id)
        assert hypothesis is not None
        t = ctx.settings.t
        cards = verdict_engine.load_card_views(session, hypothesis.project_id)
        metas = verdict_engine.load_interview_metas(session, hypothesis.project_id)
        hid, k = hypothesis.id or 0, hypothesis.k_threshold
        agent = verdict_engine.compute_verdict(cards, metas, hid, k, t)
        edits = verdict_engine.compute_verdict(cards, metas, hid, k, t, use_founder_edits=True)
        row.agent_json = facts_json(agent, k)
        row.with_edits_json = facts_json(edits, k)
        row.snapshot_at = _utcnow()
        session.add(row)
        session.commit()
    return {}


def _prompt_cards(session: Session, card_ids: list[int]) -> dict[int, PromptCard]:
    cards: dict[int, PromptCard] = {}
    for card_id in card_ids:
        card = session.get(EvidenceCard, card_id)
        if card is None:
            continue
        interview = session.get(Interview, card.interview_id)
        assert interview is not None
        cards[card_id] = PromptCard(
            id=card_id,
            pseudonym=interview.pseudonym,
            segment=interview.segment,
            relationship=interview.relationship,
            level=Level(card.level),  # the model's grade: the founder's edits stay out
            stance=Stance(card.stance),
            quote=card.quote,
        )
    return cards


def narrate(state: RoundState, runtime: Runtime[RoundContext]) -> dict[str, Any]:
    ctx = runtime.context
    with Session(ctx.engine) as session:
        row = session.get(VerdictRound, state["round_id"])
        assert row is not None and row.agent_json is not None
        hypothesis = session.get(Hypothesis, row.hypothesis_id)
        assert hypothesis is not None
        project = session.get(Project, hypothesis.project_id)
        privacy = project.privacy_mode if project else None
        facts = facts_from_json(row.agent_json)
        cards = _prompt_cards(session, facts.cited_card_ids)
        brief = HypothesisBrief(hypothesis.code, hypothesis.statement, hypothesis.type)
        k = hypothesis.k_threshold
        narrative = write_narrative(ctx.client, facts, cards, brief, k, privacy_mode=privacy)
        steelman = write_steelman(ctx.client, facts, cards, brief, k, privacy_mode=privacy)
        row.agent_json = {**row.agent_json, "narrative": narrative}
        row.steelman_json = {"text": steelman.text, "cited_card_ids": steelman.cited_card_ids}
        row.status = "revealed"
        session.add(row)
        session.commit()
    return {}


def await_final(state: RoundState, runtime: Runtime[RoundContext]) -> dict[str, Any]:
    final = interrupt({"kind": "final_call"})
    with Session(runtime.context.engine) as session:
        row = session.get(VerdictRound, state["round_id"])
        assert row is not None
        row.founder_final_json = {"verdict": final["verdict"], "confidence": final["confidence"]}
        row.founder_response = (final.get("steelman_response") or "").strip() or None
        row.status = "final"
        session.add(row)
        session.commit()
    return {}


def build_round_graph(checkpointer: SqliteSaver) -> CompiledStateGraph:
    g = StateGraph(RoundState, context_schema=RoundContext)
    for name, fn in [
        ("await_blind", await_blind), ("snapshot", snapshot), ("narrate", narrate),
        ("await_final", await_final),
    ]:  # fmt: skip
        g.add_node(name, fn)
    g.add_edge(START, "await_blind")
    g.add_edge("await_blind", "snapshot")
    g.add_edge("snapshot", "narrate")
    g.add_edge("narrate", "await_final")
    g.add_edge("await_final", END)
    return g.compile(checkpointer=checkpointer)


def latest_round_no(session: Session, hypothesis_id: int) -> int:
    row = session.exec(
        select(VerdictRound)
        .where(VerdictRound.hypothesis_id == hypothesis_id)
        .order_by(col(VerdictRound.round_no).desc())
        .limit(1)
    ).first()
    return row.round_no if row else 0
