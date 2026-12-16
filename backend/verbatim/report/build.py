"""Evidence report and customer language bank (spec 4 step 12, 5.7).

Reports are built to be shared, so quotes stay pseudonymised (`PiiMap` is never applied here)
and interviewees are named by their pseudonyms only ("Interviewee B", "Baker A"). Before a
shared report leaves the app, `routes_report` runs `find_pii` over the rendered text, with the
project's own `PiiMap` originals as extra terms, and refuses the export if anything slips in.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlmodel import Session, col, select

from verbatim.config import get_settings
from verbatim.domain import CardKind, CardStatus, Level
from verbatim.judgment import verdict as verdict_engine
from verbatim.judgment.tripwires import current_decision
from verbatim.models import (
    Challenge,
    CoachingNote,
    EvidenceCard,
    Hypothesis,
    Interview,
    Project,
    VerdictRound,
)
from verbatim.pipeline.round_graph import facts_json

TEMPLATES_DIR = Path(__file__).parent / "templates"
TRANSLATION_LABEL = "Machine translation (not evidence)"
BANK_KINDS = {
    CardKind.EMOTION.value,
    CardKind.WORKAROUND.value,
    CardKind.MONEY.value,
    CardKind.BEHAVIOUR.value,
}


@dataclass(frozen=True)
class Report:
    project_name: str
    idea: str
    hypotheses: list[dict[str, Any]]
    decision: dict[str, Any] | None
    challenges: list[dict[str, Any]]
    coaching_summary: dict[str, Any]
    language_bank: list[dict[str, Any]] = field(default_factory=list)


def language_bank(
    cards: Sequence[EvidenceCard],
    interviews: dict[int, Interview] | None = None,
) -> list[dict[str, Any]]:
    """Non-rejected cards at level >= 2 with an emotion, workaround, money or behaviour kind.

    Quotes stay in the original language and stay pseudonymised; `translation_en` is attached
    only as a separate, labelled field.
    """
    by_id = interviews or {}
    entries = []
    for card in cards:
        if card.founder_status == CardStatus.REJECTED.value or card.level < int(Level.L2):
            continue
        if not (set(card.kinds or []) & BANK_KINDS):
            continue
        iv = by_id.get(card.interview_id)
        entries.append(
            {
                "card_id": card.id,
                "quote": card.quote,
                "original_language": iv.language if iv else "en",
                "interview_pseudonym": iv.pseudonym if iv else f"Interviewee {card.interview_id}",
                "kinds": list(card.kinds or []),
                "level": card.level,
                "translation_en": card.translation_en,
                "translation_label": TRANSLATION_LABEL if card.translation_en else None,
            }
        )
    return entries


def build_report(session: Session, project_id: int) -> Report:
    project = session.get(Project, project_id)
    assert project is not None
    t = get_settings().t
    views = verdict_engine.load_card_views(session, project_id)
    metas = verdict_engine.load_interview_metas(session, project_id)
    interviews = {
        iv.id or 0: iv
        for iv in session.exec(select(Interview).where(Interview.project_id == project_id))
    }
    cards = session.exec(
        select(EvidenceCard)
        .join(Interview, col(EvidenceCard.interview_id) == col(Interview.id))
        .where(Interview.project_id == project_id)
        .order_by(col(EvidenceCard.id))
    ).all()
    hypotheses = session.exec(
        select(Hypothesis).where(Hypothesis.project_id == project_id).order_by(col(Hypothesis.id))
    ).all()

    hyp_entries = []
    for h in hypotheses:
        rounds = session.exec(
            select(VerdictRound)
            .where(VerdictRound.hypothesis_id == h.id)
            .order_by(col(VerdictRound.round_no))
        ).all()
        computed = facts_json(
            verdict_engine.compute_verdict(views, metas, h.id or 0, h.k_threshold, t),
            h.k_threshold,
        )
        latest = rounds[-1] if rounds else None
        hyp_entries.append(
            {
                "code": h.code,
                "statement": h.statement,
                "type": h.type,
                "k_threshold": h.k_threshold,
                "rounds": [
                    {
                        "round_no": r.round_no,
                        "status": r.status,
                        "founder_blind": r.founder_blind_json,
                        "agent": r.agent_json,
                        "founder_final": r.founder_final_json,
                        "founder_response": r.founder_response,
                    }
                    for r in rounds
                ],
                "latest_agent": (latest.agent_json if latest and latest.agent_json else computed),
                "latest_final": latest.founder_final_json if latest else None,
                "founder_response": latest.founder_response if latest else None,
            }
        )

    decision_row = current_decision(session, project_id)
    decision = (
        {
            "choice": decision_row.choice,
            "rationale": decision_row.rationale,
            "status": decision_row.status,
            "tripwires": decision_row.tripwires,
        }
        if decision_row
        else None
    )

    card_ids = [c.id or 0 for c in cards]
    challenges = [
        {
            "card_id": ch.card_id,
            "founder_text": ch.founder_text,
            "outcome": ch.outcome,
            "agent_text": ch.agent_text,
        }
        for ch in session.exec(
            select(Challenge).where(col(Challenge.card_id).in_(card_ids or [0]))
        )
    ]
    notes = session.exec(
        select(CoachingNote).where(col(CoachingNote.interview_id).in_(list(interviews) or [0]))
    ).all()
    by_kind = Counter(n.kind for n in notes)

    return Report(
        project_name=project.name,
        idea=project.idea,
        hypotheses=hyp_entries,
        decision=decision,
        challenges=challenges,
        coaching_summary={"total": len(notes), "by_kind": dict(by_kind)},
        language_bank=language_bank(cards, interviews),
    )


def render_markdown(report: Report) -> str:
    lines = [f"# {report.project_name} — Evidence Report", "", report.idea, "", "## Hypotheses"]
    for h in report.hypotheses:
        agent = (h["latest_agent"] or {}).get("verdict", "Not enough evidence")
        final = (h["latest_final"] or {}).get("verdict")
        lines.append(f"### {h['code']}: {h['statement']}")
        lines.append(f"- Agent verdict: **{agent}**" + (f" · Founder final: **{final}**" if final else ""))
        if h["founder_response"]:
            lines.append(f"- Answer to Steelman the No: {h['founder_response']}")
    if report.decision:
        d = report.decision
        lines += ["", "## Decision", f"**{d['choice']}** ({d['status']}): {d['rationale']}"]
    if report.language_bank:
        lines += ["", "## Customer Language Bank"]
        for item in report.language_bank:
            lines.append(f'- "{item["quote"]}" — {item["interview_pseudonym"]} ({", ".join(item["kinds"])})')
            if item["translation_en"]:
                lines.append(f"  - *{TRANSLATION_LABEL}:* {item['translation_en']}")
    return "\n".join(lines) + "\n"


def render_html(report: Report) -> str:
    env = Environment(
        loader=FileSystemLoader(TEMPLATES_DIR),
        autoescape=select_autoescape(["html", "j2"]),
    )
    return env.get_template("report.html.j2").render(
        report=report, translation_label=TRANSLATION_LABEL
    )
