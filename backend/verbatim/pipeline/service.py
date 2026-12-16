"""Persistence and plumbing helpers for the per-interview graph (Task 11).

The graph's state is checkpointed by LangGraph, so it holds plain JSON values only: turns and
cards cross node boundaries as dicts (`turn_to_dict` / `card_from_dict` and friends). The main
database holds pseudonymised text only; the placeholder -> original map is written to `PiiMap`
and used to re-identify text for display, never for a model.
"""

import re
from dataclasses import asdict, replace
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Engine
from sqlmodel import Session, col, delete, select, update

from verbatim.domain import CardKind, Level, ParsedTurn, Speaker, Stance
from verbatim.evidence.extract import GroundedCard, HypothesisBrief
from verbatim.evidence.second_opinion import SecondOpinion
from verbatim.models import (
    Challenge,
    CoachingNote,
    EvidenceCard,
    Hypothesis,
    Interview,
    PiiMap,
    RunLog,
    Turn,
)
from verbatim.privacy.pseudonymize import reidentify

ERROR_MAX_CHARS = 500

# ------------------------------------------------------------------ state (de)serialisation


def turn_to_dict(turn: ParsedTurn) -> dict[str, Any]:
    return {**asdict(turn), "speaker": turn.speaker.value}


def turn_from_dict(data: dict[str, Any]) -> ParsedTurn:
    return ParsedTurn(**{**data, "speaker": Speaker(data["speaker"])})


def card_to_dict(card: GroundedCard) -> dict[str, Any]:
    return {
        **asdict(card),
        "turn_ids": list(card.turn_ids),
        "stance": card.stance.value,
        "level": int(card.level),
        "kinds": [kind.value for kind in card.kinds],
    }


def card_from_dict(data: dict[str, Any]) -> GroundedCard:
    return GroundedCard(
        **{
            **data,
            "turn_ids": tuple(data["turn_ids"]),
            "stance": Stance(data["stance"]),
            "level": Level(data["level"]),
            "kinds": tuple(CardKind(kind) for kind in data["kinds"]),
        }
    )


def opinion_to_dict(opinion: SecondOpinion) -> dict[str, Any]:
    """What `EvidenceCard.second_opinion` stores for a second grade that ran."""
    return {
        "model": opinion.model,
        "level": int(opinion.level),
        "stance": opinion.stance.value,
        "hypothesis_code": opinion.hypothesis_code,
        "agrees": opinion.agrees,
        "independent": opinion.independent,
    }


# ------------------------------------------------------------------ pipeline inputs


def _capitalise_words(text: str) -> str:
    """Each word's first letter upper-cased, the rest left alone ("mcDonald" stays "McDonald")."""
    return " ".join(word[:1].upper() + word[1:] for word in text.split())


def known_terms_for(
    interviewee_name: str | None, company: str | None, extra: list[str] | None
) -> list[str]:
    """Terms `pseudonymize` must always replace: name and company, then the founder's list.

    The name and company are capitalised word by word, because the pseudonymiser propagates
    only capitalised name tokens ("Dubois" from "Marie Dubois") on their own. The founder's
    own list is passed as given. Blank entries are dropped.
    """
    terms = [_capitalise_words(t) for t in (interviewee_name, company) if t and t.strip()]
    return terms + [t for t in (extra or []) if t.strip()]


# A transcript's own role labels ("Speaker 1", "Interviewer"): not names, so never redacted.
_GENERIC_SPEAKER = re.compile(
    r"^(?:(?:speaker|interviewer|interviewee|participant|respondent|moderator|researcher|host"
    # A suffix is digits ("Int1") or a short word after a space ("Host B"), never glued
    # letters: "Intan" and "Hostin" are names, not "int" or "host" plus a suffix.
    r"|guest|customer|client|user|founder|int|resp)(?:\s*\d{1,3}|\s+\w{1,3})?"
    r"|[a-z]{1,3}\s*\d+)$",  # or S1 / P1 / R2 style codes
    re.IGNORECASE,
)
# Shorter labels ("Q", "A", "I", "R") are roles, and as redaction terms they would replace every
# "a" or "I" in the text: the known-term sweep has no minimum length of its own.
_MIN_SPEAKER_TERM_CHARS = 3


def speaker_terms(raw_speakers: list[str | None]) -> list[str]:
    """The transcript's speaker names as extra known terms, capitalised word by word.

    A labelled transcript names people in its speaker labels ("Marie: ..."); the same names
    turn up in the text ("thanks marie"), where NER may miss them. Generic role labels such as
    "Speaker 1", "Moderator" or "S1" and labels under 3 characters ("Q", "A", "I") are skipped:
    as terms they would redact those words, or every "a" and "I", all through the text.
    """
    terms: dict[str, str] = {}
    for raw in raw_speakers:
        label = (raw or "").strip()
        if len(label) >= _MIN_SPEAKER_TERM_CHARS and not _GENERIC_SPEAKER.match(label):
            term = _capitalise_words(raw)
            terms.setdefault(term.casefold(), term)
    return list(terms.values())


def apply_speaker_answer(turns: list[ParsedTurn], answer: dict[str, Any]) -> list[ParsedTurn]:
    """Apply the founder's speaker check to the guessed turns.

    `interviewer_raw_speaker` makes every turn of that named speaker the interviewer and every
    other named turn the interviewee. `overrides` ({turn idx: speaker}) win over everything.
    """
    raw = answer.get("interviewer_raw_speaker")
    overrides = {int(k): Speaker(v) for k, v in (answer.get("overrides") or {}).items()}
    fixed: list[ParsedTurn] = []
    for turn in turns:
        speaker = turn.speaker
        if raw is not None and turn.raw_speaker is not None:
            speaker = Speaker.INTERVIEWER if turn.raw_speaker == raw else Speaker.INTERVIEWEE
        fixed.append(replace(turn, speaker=overrides.get(turn.idx, speaker)))
    return fixed


# ------------------------------------------------------------------ card merge


def _overlaps(a: GroundedCard, b: GroundedCard) -> bool:
    return a.char_start < b.char_end and b.char_start < a.char_end


def _merge_group(group: list[GroundedCard], turn_text: str) -> GroundedCard:
    winner = max(group, key=lambda c: (int(c.level), c.confidence))
    start = min(c.char_start for c in group)
    end = max(c.char_end for c in group)
    return replace(
        winner,
        # Both spans are slices of the same turn, so their union is still verbatim transcript.
        quote=turn_text[start:end],
        char_start=start,
        char_end=end,
        turn_ids=tuple(dict.fromkeys(tid for c in group for tid in c.turn_ids)),
        kinds=tuple(dict.fromkeys(kind for c in group for kind in c.kinds)),
        # A fuzzy member keeps the merged card on the "always second-opinion" path.
        grounding_method="fuzzy" if any(c.grounding_method == "fuzzy" for c in group) else "exact",
        needs_eye=any(c.needs_eye for c in group),
    )


def merge_overlapping_cards(
    cards: list[GroundedCard], turns: list[ParsedTurn]
) -> list[GroundedCard]:
    """Merge cards of one turn whose spans overlap and that share hypothesis and stance.

    Two overlapping quotes making the same claim are one piece of evidence, so the verdict
    must not weigh them twice. The merged card keeps the highest level (ties: the higher
    confidence) with that card's rationale and provenance, the union of the kinds and cited
    turns, and the union span sliced from the turn text. Overlap chains (A-B, B-C) merge into
    one. Cards keep the order of their first member.
    """
    text = {t.idx: t.text for t in turns}
    groups: list[list[GroundedCard]] = []
    for card in sorted(cards, key=lambda c: (c.turn_idx, c.char_start, c.char_end)):
        for group in groups:
            same_claim = (group[0].turn_idx, group[0].hypothesis_code, group[0].stance) == (
                card.turn_idx,
                card.hypothesis_code,
                card.stance,
            )
            if same_claim and any(_overlaps(card, member) for member in group):
                group.append(card)
                break
        else:
            groups.append([card])
    order = {id(card): i for i, card in enumerate(cards)}
    groups.sort(key=lambda g: min(order[id(c)] for c in g))
    return [g[0] if len(g) == 1 else _merge_group(g, text[g[0].turn_idx]) for g in groups]


# ------------------------------------------------------------------ database writes


INTERRUPTED = "interrupted"


def fail_interrupted(engine: Engine) -> int:
    """Mark interviews left "processing" by a stopped process as failed; returns how many.

    Run at startup: nothing is processing then, so such a row can only be a run that died.
    A retry resumes it from its checkpoint.
    """
    with Session(engine) as session:
        stuck = session.exec(select(Interview).where(Interview.status == "processing")).all()
        for interview in stuck:
            interview.status, interview.error = "failed", INTERRUPTED
            session.add(interview)
        session.commit()
        return len(stuck)


def delete_interview(session: Session, interview_id: int) -> None:
    """Delete an interview and everything derived from it (cards, turns, PII map, coaching).

    The run log is kept: it is the cost history. The caller deletes the checkpoint thread and
    any uploaded audio, and commits.
    """
    card_ids = select(EvidenceCard.id).where(EvidenceCard.interview_id == interview_id)
    session.exec(delete(Challenge).where(col(Challenge.card_id).in_(card_ids)))
    for model in (EvidenceCard, CoachingNote, Turn, PiiMap):
        session.exec(delete(model).where(model.interview_id == interview_id))
    session.exec(delete(Interview).where(col(Interview.id) == interview_id))


def set_status(engine: Engine, interview_id: int, status: str, error: str | None = None) -> None:
    with Session(engine) as session:
        interview = session.get(Interview, interview_id)
        if interview is None:
            return
        interview.status = status
        interview.error = error[:ERROR_MAX_CHARS] if error else None
        session.add(interview)
        session.commit()


def write_pii_map(engine: Engine, interview_id: int, mapping: dict[str, str]) -> None:
    """Replace the interview's placeholder map (a re-run writes the same map again)."""
    with Session(engine) as session:
        session.exec(delete(PiiMap).where(PiiMap.interview_id == interview_id))
        for placeholder, original in mapping.items():
            session.add(
                PiiMap(interview_id=interview_id, placeholder=placeholder, original=original)
            )
        session.commit()


def pii_map(session: Session, interview_id: int) -> dict[str, str]:
    rows = session.exec(select(PiiMap).where(PiiMap.interview_id == interview_id)).all()
    return {row.placeholder: row.original for row in rows}


def display_text(text: str, mapping: dict[str, str]) -> str:
    """Pseudonymised text re-identified for the founder's screen (never for a model)."""
    return reidentify(text, mapping)


def save_turns(engine: Engine, interview_id: int, turns: list[ParsedTurn]) -> None:
    """Replace the interview's Turn rows with the final (pseudonymised, merged) turns."""
    with Session(engine) as session:
        session.exec(delete(Turn).where(Turn.interview_id == interview_id))
        for t in turns:
            session.add(
                Turn(
                    interview_id=interview_id,
                    idx=t.idx,
                    speaker=t.speaker.value,
                    start_s=t.start_s,
                    end_s=t.end_s,
                    text_pseudo=t.text,
                )
            )
        session.commit()


def hypothesis_briefs(session: Session, project_id: int) -> list[HypothesisBrief]:
    rows = session.exec(
        select(Hypothesis).where(Hypothesis.project_id == project_id).order_by(Hypothesis.id)
    ).all()
    return [HypothesisBrief(code=h.code, statement=h.statement, type=h.type) for h in rows]


def save_cards(
    engine: Engine,
    interview_id: int,
    project_id: int,
    cards: list[GroundedCard],
    second_opinions: list[dict[str, Any] | None],
) -> None:
    """Replace the interview's evidence cards.

    `turn_ids` starts with the turn the quote was found in (`char_span` is within that turn's
    pseudonymised text). `second_opinions[i]` is card i's stored second-opinion JSON (or None).
    """
    with Session(engine) as session:
        ids = {
            h.code: h.id
            for h in session.exec(select(Hypothesis).where(Hypothesis.project_id == project_id))
        }
        session.exec(delete(EvidenceCard).where(EvidenceCard.interview_id == interview_id))
        for card, opinion in zip(cards, second_opinions or [None] * len(cards), strict=True):
            session.add(
                EvidenceCard(
                    interview_id=interview_id,
                    turn_ids=list(dict.fromkeys((card.turn_idx, *card.turn_ids))),
                    quote=card.quote,
                    char_span=[card.char_start, card.char_end],
                    hypothesis_id=ids.get(card.hypothesis_code) if card.hypothesis_code else None,
                    stance=card.stance.value,
                    level=int(card.level),
                    kinds=[kind.value for kind in card.kinds],
                    rationale=card.rationale,
                    confidence=card.confidence,
                    model=card.model,
                    prompt_version=card.prompt_version,
                    second_opinion=opinion,
                    needs_eye=card.needs_eye,
                )
            )
        session.commit()


def record_audio_deleted(engine: Engine, interview_id: int, at: datetime | None) -> None:
    with Session(engine) as session:
        interview = session.get(Interview, interview_id)
        if interview is not None:
            interview.audio_deleted_at = at
            session.add(interview)
            session.commit()


def tag_runlog_project(engine: Engine, interview_id: int, project_id: int) -> None:
    """Give this interview's run-log rows their project (the LLM client logs the interview)."""
    with Session(engine) as session:
        session.exec(
            update(RunLog)
            .where(RunLog.interview_id == interview_id, col(RunLog.project_id).is_(None))
            .values(project_id=project_id)
        )
        session.commit()


def now_utc() -> datetime:
    return datetime.now(UTC)
