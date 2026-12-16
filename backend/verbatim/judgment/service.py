"""Database-facing glue for the judgment layer: round views and the project's bias notes."""

from sqlmodel import Session, col, select

from verbatim.config import Thresholds
from verbatim.domain import RoundView, Verdict
from verbatim.hypotheses.service import goalpost_moves
from verbatim.judgment import verdict as verdict_engine
from verbatim.judgment.bias_mirror import BiasNote, compute_bias_mirror
from verbatim.models import Hypothesis, VerdictRound


def round_views(session: Session, project_id: int) -> list[RoundView]:
    """The project's rounds that have a frozen verdict, as the bias mirror reads them."""
    hypotheses = {
        h.id or 0: h
        for h in session.exec(select(Hypothesis).where(Hypothesis.project_id == project_id))
    }
    rows = session.exec(
        select(VerdictRound)
        .where(col(VerdictRound.hypothesis_id).in_(list(hypotheses) or [0]))
        .order_by(col(VerdictRound.hypothesis_id), col(VerdictRound.round_no))
    ).all()
    views = []
    for row in rows:
        if not row.agent_json or not row.with_edits_json:
            continue
        final = row.founder_final_json or {}
        views.append(
            RoundView(
                hypothesis_id=row.hypothesis_id,
                hypothesis_code=hypotheses[row.hypothesis_id].code,
                agent_verdict=Verdict(row.agent_json["verdict"]),
                with_edits_verdict=Verdict(row.with_edits_json["verdict"]),
                founder_final_verdict=Verdict(final["verdict"]) if final.get("verdict") else None,
                final_confidence=final.get("confidence"),
            )
        )
    return views


def project_bias_notes(session: Session, project_id: int, t: Thresholds) -> list[BiasNote]:
    hypotheses = session.exec(select(Hypothesis).where(Hypothesis.project_id == project_id)).all()
    return compute_bias_mirror(
        verdict_engine.load_card_views(session, project_id),
        verdict_engine.load_interview_metas(session, project_id),
        round_views(session, project_id),
        goalpost_moves(session, project_id),
        {h.id or 0: h.prior_confidence for h in hypotheses},
        t,
        code_by_id={h.id or 0: h.code for h in hypotheses},
    )
