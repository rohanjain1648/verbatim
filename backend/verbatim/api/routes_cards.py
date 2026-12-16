"""Cards API (spec 4 steps 6-7): the evidence board, one-by-one review, challenge, translation.

There is deliberately no bulk endpoint: every accept, reject and re-tag is one card, one call.
The database holds pseudonymised text; what this module returns is re-identified locally with
the interview's PiiMap, and only pseudonymised text is ever sent to a model.
"""

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, col, select

from verbatim import db
from verbatim.api.deps import get_llm_client
from verbatim.config import get_settings
from verbatim.domain import CardStatus, Level, ParsedTurn, Speaker, Stance
from verbatim.evidence.extract import HypothesisBrief
from verbatim.judgment import verdict as verdict_engine
from verbatim.judgment.challenge import ChallengeCard, challenge_card
from verbatim.llm.client import LlmClient, LlmError, LlmUnavailableError
from verbatim.llm.schemas import TranslateOut
from verbatim.models import Challenge, EvidenceCard, Hypothesis, Interview, Project, Turn
from verbatim.pipeline.service import display_text, pii_map

router = APIRouter()

SessionDep = Annotated[Session, Depends(db.get_session)]
ClientDep = Annotated[LlmClient, Depends(get_llm_client)]

TRANSLATION_LABEL = "Machine translation (not evidence)"
REVIEW_ACTIONS = ("accept", "reject", "retag")


class ReviewIn(BaseModel):
    action: str
    reason: str | None = None
    hypothesis_id: int | None = None
    stance: str | None = None
    level: int | None = None


class ChallengeIn(BaseModel):
    text: str


# ------------------------------------------------------------------ helpers


def _card(session: Session, card_id: int) -> EvidenceCard:
    card = session.get(EvidenceCard, card_id)
    if card is None:
        raise HTTPException(404, "Card not found")
    return card


def _interview(session: Session, interview_id: int) -> Interview:
    interview = session.get(Interview, interview_id)
    assert interview is not None
    return interview


def _turns(session: Session, interview_id: int) -> list[ParsedTurn]:
    rows = session.exec(
        select(Turn).where(Turn.interview_id == interview_id).order_by(col(Turn.idx))
    ).all()
    return [
        ParsedTurn(r.idx, Speaker(r.speaker), None, r.start_s, r.end_s, r.text_pseudo)
        for r in rows
    ]


def card_json(
    card: EvidenceCard,
    interview: Interview,
    codes: dict[int, str],
    mapping: dict[str, str],
    start_s: float | None,
) -> dict[str, Any]:
    """One card as the API shows it: both grades, re-identified quote, pseudonym, timestamp."""
    return {
        "id": card.id,
        "interview_id": card.interview_id,
        "interview_pseudonym": interview.pseudonym,
        "segment": interview.segment,
        "relationship": interview.relationship,
        "language": interview.language,
        "turn_ids": card.turn_ids,
        "char_span": card.char_span,
        "start_s": start_s,
        "quote": display_text(card.quote, mapping),
        "hypothesis_id": card.hypothesis_id,
        "hypothesis_code": codes.get(card.hypothesis_id or 0),
        "stance": card.stance,
        "level": card.level,
        "kinds": card.kinds,
        "rationale": card.rationale,
        "confidence": card.confidence,
        "model": card.model,
        "prompt_version": card.prompt_version,
        "second_opinion": card.second_opinion,
        "needs_eye": card.needs_eye,
        "founder_status": card.founder_status,
        "founder_reason": card.founder_reason,
        "founder_hypothesis_id": card.founder_hypothesis_id,
        "founder_stance": card.founder_stance,
        "founder_level": card.founder_level,
        "translation_en": card.translation_en,
    }


def _context(session: Session, card: EvidenceCard) -> dict[str, Any]:
    interview = _interview(session, card.interview_id)
    codes = {
        h.id or 0: h.code
        for h in session.exec(select(Hypothesis).where(Hypothesis.project_id == interview.project_id))
    }
    turn = session.exec(
        select(Turn).where(
            Turn.interview_id == card.interview_id,
            Turn.idx == (card.turn_ids[0] if card.turn_ids else -1),
        )
    ).first()
    return {
        "interview": interview,
        "codes": codes,
        "mapping": pii_map(session, card.interview_id),
        "start_s": turn.start_s if turn else None,
    }


def _show(session: Session, card: EvidenceCard) -> dict[str, Any]:
    ctx = _context(session, card)
    return card_json(card, ctx["interview"], ctx["codes"], ctx["mapping"], ctx["start_s"])


# ------------------------------------------------------------------ board


@router.get("/api/projects/{project_id}/board")
def board(
    project_id: int,
    session: SessionDep,
    hypothesis: int | None = None,
    stance: str | None = None,
    level_min: int | None = None,
    interview: int | None = None,
) -> list[dict[str, Any]]:
    """The project's cards, \"deciding first\": needs-eye cards, then those a verdict cites."""
    if session.get(Project, project_id) is None:
        raise HTTPException(404, "Project not found")
    t = get_settings().t
    hypotheses = session.exec(select(Hypothesis).where(Hypothesis.project_id == project_id)).all()
    codes = {h.id or 0: h.code for h in hypotheses}
    views = verdict_engine.load_card_views(session, project_id)
    metas = verdict_engine.load_interview_metas(session, project_id)
    cited: set[int] = set()
    for h in hypotheses:
        facts = verdict_engine.compute_verdict(views, metas, h.id or 0, h.k_threshold, t)
        cited.update(facts.cited_card_ids)

    rows = session.exec(
        select(EvidenceCard, Interview)
        .join(Interview, col(EvidenceCard.interview_id) == col(Interview.id))
        .where(Interview.project_id == project_id)
        .order_by(col(EvidenceCard.id))
    ).all()
    mappings: dict[int, dict[str, str]] = {}
    starts: dict[tuple[int, int], float | None] = {}
    for turn in session.exec(
        select(Turn).join(Interview, col(Turn.interview_id) == col(Interview.id)).where(
            Interview.project_id == project_id
        )
    ):
        starts[(turn.interview_id, turn.idx)] = turn.start_s

    out = []
    for card, iv in rows:
        if hypothesis is not None and card.hypothesis_id != hypothesis:
            continue
        if stance is not None and card.stance != stance:
            continue
        if level_min is not None and card.level < level_min:
            continue
        if interview is not None and card.interview_id != interview:
            continue
        mapping = mappings.setdefault(iv.id or 0, pii_map(session, iv.id or 0))
        start = starts.get((iv.id or 0, card.turn_ids[0])) if card.turn_ids else None
        out.append(card_json(card, iv, codes, mapping, start))
    out.sort(key=lambda c: (not c["needs_eye"], c["id"] not in cited, c["id"]))
    return out


# ------------------------------------------------------------------ one card


@router.get("/api/cards/{card_id:int}")
def get_card(card_id: int, session: SessionDep) -> dict[str, Any]:
    return _show(session, _card(session, card_id))


@router.post("/api/cards/{card_id:int}/review")
def review_card(card_id: int, body: ReviewIn, session: SessionDep) -> dict[str, Any]:
    card = _card(session, card_id)
    if body.action not in REVIEW_ACTIONS:
        raise HTTPException(422, "Action must be accept, reject or retag")
    if body.action == "accept":
        card.founder_status = CardStatus.ACCEPTED.value
        card.founder_reason = None
    elif body.action == "reject":
        if not (body.reason or "").strip():
            raise HTTPException(422, "A reason is required to reject a card")
        card.founder_status = CardStatus.REJECTED.value
        card.founder_reason = body.reason.strip()  # type: ignore[union-attr]
    else:
        if body.hypothesis_id is None and body.stance is None and body.level is None:
            raise HTTPException(422, "Nothing to change")
        if body.level is not None:
            if not 0 <= body.level <= 5:
                raise HTTPException(422, "Level must be 0 to 5")
            card.founder_level = int(Level(body.level))
        if body.stance is not None:
            try:
                card.founder_stance = Stance(body.stance).value
            except ValueError:
                raise HTTPException(422, "Stance must be supports, contradicts or neutral") from None
        if body.hypothesis_id is not None:
            if session.get(Hypothesis, body.hypothesis_id) is None:
                raise HTTPException(422, "Unknown hypothesis")
            card.founder_hypothesis_id = body.hypothesis_id
        card.founder_status = CardStatus.EDITED.value
        card.founder_reason = (body.reason or "").strip() or card.founder_reason
    card.edits = [
        *card.edits,
        {
            "action": body.action,
            "reason": body.reason,
            "level": body.level,
            "stance": body.stance,
            "hypothesis_id": body.hypothesis_id,
            "at": datetime.now(UTC).isoformat(),
        },
    ]
    session.add(card)
    session.commit()
    session.refresh(card)
    return _show(session, card)


@router.post("/api/cards/{card_id:int}/challenge")
def challenge(
    card_id: int, body: ChallengeIn, session: SessionDep, client: ClientDep
) -> dict[str, Any]:
    card = _card(session, card_id)
    if not body.text.strip():
        raise HTTPException(422, "Say why you think this card is wrong")
    interview = _interview(session, card.interview_id)
    project = session.get(Project, interview.project_id)
    hypotheses = session.exec(
        select(Hypothesis).where(Hypothesis.project_id == interview.project_id).order_by(col(Hypothesis.id))
    ).all()
    codes = {h.id or 0: h.code for h in hypotheses}
    by_code = {h.code: h.id for h in hypotheses}
    subject = ChallengeCard(
        quote=card.quote,
        turn_idx=card.turn_ids[0] if card.turn_ids else 0,
        hypothesis_code=codes.get(card.hypothesis_id or 0),
        stance=Stance(card.stance),
        level=Level(card.level),
    )
    try:
        outcome = challenge_card(
            client,
            subject,
            _turns(session, card.interview_id),
            body.text,
            [HypothesisBrief(h.code, h.statement, h.type) for h in hypotheses],
            interview_id=card.interview_id,
            privacy_mode=project.privacy_mode if project else None,
        )
    except LlmUnavailableError:
        raise HTTPException(503, "Challenge is unavailable right now") from None
    except LlmError:
        raise HTTPException(502, "Challenge could not read the model's answer") from None

    session.add(
        Challenge(
            card_id=card_id,
            founder_text=body.text,
            outcome=outcome.outcome,
            agent_text=outcome.text,
            cited_turns=outcome.cited_turns,
        )
    )
    if outcome.outcome == "revised":
        if outcome.new_level is not None:
            card.level = outcome.new_level
        if outcome.new_stance is not None:
            card.stance = outcome.new_stance.value
        card.hypothesis_id = by_code.get(outcome.new_hypothesis_code or "")
        card.model = card.model if card.model.startswith("challenge:") else f"challenge:{card.model}"
        card.needs_eye = False
        session.add(card)
    session.commit()
    return {
        "outcome": outcome.outcome,
        "text": outcome.text,
        "cited_turns": outcome.cited_turns,
        "new_level": outcome.new_level,
        "new_stance": outcome.new_stance.value if outcome.new_stance else None,
        "new_hypothesis_code": outcome.new_hypothesis_code,
        "card": _show(session, card),
    }


@router.post("/api/cards/{card_id:int}/translate")
def translate(card_id: int, session: SessionDep, client: ClientDep) -> dict[str, Any]:
    card = _card(session, card_id)
    if card.translation_en is None:
        interview = _interview(session, card.interview_id)
        project = session.get(Project, interview.project_id)
        try:
            out = client.complete_json(
                "fast",
                "translate",
                {"text": card.quote},
                TranslateOut,
                "interview",
                step="translate",
                interview_id=card.interview_id,
                privacy_mode=project.privacy_mode if project else None,
            )
        except LlmUnavailableError:
            raise HTTPException(503, "Translation is unavailable right now") from None
        except LlmError:
            raise HTTPException(502, "Translation could not read the model's answer") from None
        assert isinstance(out, TranslateOut)
        card.translation_en = out.translation
        session.add(card)
        session.commit()
    mapping = pii_map(session, card.interview_id)
    return {
        "translation": display_text(card.translation_en or "", mapping),
        "label": TRANSLATION_LABEL,
    }
