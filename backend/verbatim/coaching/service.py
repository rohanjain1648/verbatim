"""Interviewer coaching for a finished interview (spec 4 step 3, 7.1 step 7), as a post-process hook.

`run_coaching` is the second post-process hook (after the hypothesis lock). It reads the saved,
pseudonymised turns and writes `CoachingNote` rows:

- `talk_ratio`: only when the interviewer's share of the words is above the warning threshold.
  The percentage in the text is computed here, never by a model.
- `leading`, `hypothetical`, `pitch`: one per flagged interviewer question. `HYPOTHETICAL_RE`
  flags the obvious hypotheticals without a model; the rest go to a fast model.
- `missed_followup`: an interviewee turn about money, time, a workaround or a strong feeling that
  the interviewer moved on from, as judged by a fast model.

Every stored quote is the transcript's own text of the cited turn; a note whose quote cannot be
found there is dropped. Notes hold placeholders (never real names): the founder's screen
re-identifies them with the interview's PiiMap.

A model that is down, answers badly or rejects the request (any `LlmError`) must not fail the
interview: its notes are skipped, the deterministic ones are kept, and nothing is invented. Only
`PrivacyViolation` is left to propagate: it means interview content was about to go where it must
not, and that has to stay loud. The hook never commits (the runner does).
"""

import re

from sqlmodel import Session, col, delete, select

from verbatim.coaching.followups import candidate_followups, check_followups
from verbatim.coaching.questions import (
    QuestionFlag,
    QuestionSpan,
    classify_with_model,
    locate_questions,
    prefilter,
)
from verbatim.coaching.talk_ratio import talk_ratio
from verbatim.config import Settings, get_settings
from verbatim.domain import ParsedTurn, Speaker
from verbatim.evidence.grounding import ground_quote
from verbatim.llm.client import LlmClient, LlmError, LlmUnavailableError, PrivacyViolation
from verbatim.models import CoachingNote, Interview, Project, Turn
from verbatim.pipeline import interview_graph

# What a question note says when there is no rewrite to offer (the pattern filter has none).
TIPS = {
    "leading": "This question suggests the answer. Ask what they did, without hinting at it.",
    "hypothetical": "This asks what they would do. Ask about the last time it really happened.",
    "pitch": "This sells your solution. Ask about their own life and what they do today first.",
}
_QUESTION_MARK = re.compile(r"\s*\?+")


def load_turns(session: Session, interview_id: int) -> list[ParsedTurn]:
    """The interview's saved turns (pseudonymised text), in order."""
    rows = session.exec(
        select(Turn).where(Turn.interview_id == interview_id).order_by(col(Turn.idx))
    ).all()
    return [
        ParsedTurn(
            idx=row.idx,
            speaker=Speaker(row.speaker),
            raw_speaker=None,
            start_s=row.start_s,
            end_s=row.end_s,
            text=row.text_pseudo,
        )
        for row in rows
    ]


def _talk_ratio_note(turns: list[ParsedTurn], limit: float) -> list[CoachingNote]:
    ratio = talk_ratio(turns)
    if ratio <= limit:
        return []
    text = f"You spoke {round(ratio * 100)}% of the words; aim for under {round(limit * 100)}%."
    return [CoachingNote(kind="talk_ratio", turn_ids=[], quote="", suggestion=text)]


def _quote_question(
    turn: ParsedTurn, question: QuestionSpan, flagged: str, fuzzy_min: int
) -> str | None:
    """The question as the interviewer's turn words it (with its "?"), or None if not found.

    The search stays inside the question's own sentence: a short question ("Right?", "Why?")
    must not be taken from an earlier "All right" or "Why" of the same turn. `ground_quote`
    refuses interviewer turns (their words are never evidence); a coaching note quotes the
    interviewer on purpose, so the sentence is offered to it as unattributed.
    """
    sentence = turn.text[question.start : question.end]
    probe = ParsedTurn(turn.idx, Speaker.UNKNOWN, None, None, None, sentence)
    found = ground_quote(flagged, [probe], [turn.idx], fuzzy_min)
    if not found.ok or found.char_start is None or found.char_end is None:
        return None
    end = found.char_end
    mark = _QUESTION_MARK.match(sentence, end)
    if mark:
        end = mark.end()  # grounding ignores punctuation; the quote keeps its question mark
    return sentence[found.char_start : end]


def _question_note(
    turn: ParsedTurn, question: QuestionSpan, flag: QuestionFlag, fuzzy_min: int
) -> list[CoachingNote]:
    if flag.kind == "ok":
        return []
    quote = _quote_question(turn, question, flag.text, fuzzy_min)
    if quote is None:
        return []
    suggestion = flag.rewrite or TIPS[flag.kind]
    return [CoachingNote(kind=flag.kind, turn_ids=[turn.idx], quote=quote, suggestion=suggestion)]


def _question_notes(
    turns: list[ParsedTurn],
    client: LlmClient | None,
    privacy_mode: str,
    interview_id: int,
    fuzzy_min: int,
) -> tuple[list[CoachingNote], bool]:
    """Notes for the interviewer's questions, and whether the model was found unavailable."""
    asked = [
        (turn, question)
        for turn in turns
        if turn.speaker == Speaker.INTERVIEWER and "?" in turn.text
        for question in locate_questions(turn.text)
    ]
    texts = [question.text for _, question in asked]
    flagged, rest = prefilter(texts)
    unavailable = False
    if client is not None and rest:
        try:
            flagged += classify_with_model(
                client,
                texts,
                rest,
                content="interview",
                privacy_mode=privacy_mode,
                interview_id=interview_id,
            )
        except PrivacyViolation:
            raise  # a bug that would leak interview content: never swallowed
        except LlmUnavailableError:
            unavailable = True
        except LlmError:
            pass  # unreadable answer or a failed request: no model notes, the others stay
    notes: list[CoachingNote] = []
    for position, flag in sorted(flagged, key=lambda pair: pair[0]):
        turn, question = asked[position]
        notes.extend(_question_note(turn, question, flag, fuzzy_min))
    return notes, unavailable


def _followup_notes(
    turns: list[ParsedTurn],
    client: LlmClient | None,
    privacy_mode: str,
    interview_id: int,
    fuzzy_min: int,
) -> list[CoachingNote]:
    candidates = candidate_followups(turns)
    if client is None or not candidates:
        return []
    try:
        return check_followups(
            client,
            turns,
            candidates,
            privacy_mode=privacy_mode,
            interview_id=interview_id,
            fuzzy_min=fuzzy_min,
        )
    except PrivacyViolation:
        raise  # a bug that would leak interview content: never swallowed
    except LlmError:
        return []  # unavailable, unreadable or a failed request: no model notes


def run_coaching(
    session: Session,
    interview_id: int,
    client: LlmClient | None = None,
    settings: Settings | None = None,
) -> None:
    """Replace the interview's coaching notes with a fresh set (safe to run again).

    The pipeline passes its LLM client and settings (see `interview_graph.POST_PROCESS_HOOKS`);
    without a client only the deterministic notes are written. The interview's project decides
    the privacy mode of every model call. The old notes are deleted only once the new ones are
    ready, so an unexpected error leaves them in place.
    """
    interview = session.get(Interview, interview_id)
    if interview is None:
        return
    project = session.get(Project, interview.project_id)
    privacy_mode = project.privacy_mode if project is not None else "standard"
    t = (settings or get_settings()).t
    turns = load_turns(session, interview_id)

    notes = _talk_ratio_note(turns, t.talk_ratio_warning)
    question_notes, unavailable = _question_notes(
        turns, client, privacy_mode, interview_id, t.fuzzy_min
    )
    notes += question_notes
    if not unavailable:  # a model that just failed to answer will not answer this either
        notes += _followup_notes(turns, client, privacy_mode, interview_id, t.fuzzy_min)

    session.exec(delete(CoachingNote).where(col(CoachingNote.interview_id) == interview_id))
    for note in notes:
        note.interview_id = interview_id
        session.add(note)


def list_notes(session: Session, interview_id: int) -> list[CoachingNote]:
    """The interview's notes ordered by kind, then by the first turn they cite."""
    rows = session.exec(select(CoachingNote).where(CoachingNote.interview_id == interview_id))
    return sorted(
        rows.all(),
        key=lambda n: (n.kind, n.turn_ids[0] if n.turn_ids else -1, n.id or 0),
    )


# After the hypothesis lock (which registers itself first).
interview_graph.register_post_process_hook(run_coaching)
