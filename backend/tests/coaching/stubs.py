"""Test doubles and builders for the coaching tests (Task 13). Import as `from .stubs import ...`."""

import re
from collections.abc import Callable
from typing import Any

from evidence.stubs import StubRunLog
from helpers import pt
from pydantic import BaseModel
from sqlalchemy import Engine
from sqlmodel import Session, select

from verbatim.domain import ParsedTurn
from verbatim.llm.prompts import load_prompt
from verbatim.llm.schemas import (
    ClassifyQuestionsOut,
    FollowupCheck,
    FollowupCheckOut,
    QuestionClassification,
)
from verbatim.models import CoachingNote, Interview, PiiMap, Project, RunLog, Turn

_QUESTION_LINE = re.compile(r"^\[(\d+)\] (.*)$", re.MULTILINE)
_CANDIDATE = re.compile(r"^\[candidate (\d+)\]$", re.MULTILINE)

# A short interview that trips every deterministic check: the interviewer talks a lot, asks a
# hypothetical question, and moves on after the interviewee mentions money.
CHATTY_TURNS = [
    pt(0, "interviewer", "Thanks for making time today, I really appreciate it. Tell me about "
       "your bakery and how a normal morning goes there, from the first oven to the last sale."),
    pt(1, "interviewee", "We throw away about 40 euros of bread a day."),
    pt(2, "interviewer", "Cool. What apps do you use? Would you pay 30 euros a month for a tool?"),
    pt(3, "interviewee", "Maybe."),
]  # fmt: skip


class CoachStub:
    """A canned LlmClient for the two coaching prompts; every call is recorded.

    `flags` maps a question's text to `(flags, rewrite)`; any other question is answered with
    no flags. `missed` maps a candidate's turn idx to `(quote, suggested_followup)`; any other
    candidate is answered as not missed. `errors` maps a prompt id to an exception raised
    instead of answering. Like the real client, it renders the real prompt first.
    """

    def __init__(
        self,
        flags: dict[str, tuple[list[str], str | None]] | None = None,
        missed: dict[int, tuple[str, str | None]] | None = None,
        errors: dict[str, Exception] | None = None,
        reply: Callable[[str, str], BaseModel] | None = None,
    ) -> None:
        self.flags = flags or {}
        self.missed = missed or {}
        self.errors = errors or {}
        self.reply = reply
        self.runlog = StubRunLog()
        self.calls: list[dict[str, Any]] = []

    def prompts(self, prompt_id: str) -> list[dict[str, Any]]:
        return [c for c in self.calls if c["prompt_id"] == prompt_id]

    def complete_json(
        self,
        role: str,
        prompt_id: str,
        variables: dict[str, Any],
        schema: type[BaseModel],
        content: str = "interview",
        *,
        step: str,
        interview_id: int | None = None,
        privacy_mode: str | None = None,
    ) -> BaseModel:
        rendered = load_prompt(prompt_id).render(variables)
        self.calls.append(
            {
                "role": role, "prompt_id": prompt_id, "variables": variables, "schema": schema,
                "content": content, "step": step, "interview_id": interview_id,
                "privacy_mode": privacy_mode, "rendered": rendered,
            }
        )  # fmt: skip
        if prompt_id in self.errors:
            raise self.errors[prompt_id]
        self.runlog.entries.append(RunLog(step=step, provider="stub", model="stub-fast"))
        if self.reply is not None:
            return self.reply(prompt_id, rendered)
        if prompt_id == "classify_questions":
            out = []
            for idx, text in _QUESTION_LINE.findall(rendered):
                flags, rewrite = self.flags.get(text, ([], None))
                out.append(
                    QuestionClassification(idx=int(idx), flags=flags, reason="r", rewrite=rewrite)
                )
            return ClassifyQuestionsOut(classifications=out)
        assert prompt_id == "followup_check", prompt_id
        checks = []
        for idx in _CANDIDATE.findall(rendered):
            quote, follow = self.missed.get(int(idx), ("", None))
            checks.append(
                FollowupCheck(
                    turn_idx=int(idx), missed=int(idx) in self.missed, quote=quote,
                    why="The interviewer moved on.", suggested_followup=follow,
                )
            )  # fmt: skip
        return FollowupCheckOut(checks=checks)


def make_interview_with_turns(
    engine: Engine,
    turns: list[ParsedTurn],
    *,
    privacy_mode: str = "standard",
    pii: dict[str, str] | None = None,
) -> int:
    """A project and an interview holding `turns` (as pseudonymised Turn rows); returns its id."""
    with Session(engine) as session:
        project = Project(name="Fournil", idea="Bread", privacy_mode=privacy_mode)
        session.add(project)
        session.commit()
        interview = Interview(
            project_id=project.id or 0, pseudonym="P1", segment="bakers", source_type="txt",
            status="done",
        )  # fmt: skip
        session.add(interview)
        session.commit()
        assert interview.id is not None
        for t in turns:
            session.add(
                Turn(
                    interview_id=interview.id,
                    idx=t.idx,
                    speaker=t.speaker.value,
                    text_pseudo=t.text,
                )
            )
        for placeholder, original in (pii or {}).items():
            session.add(
                PiiMap(interview_id=interview.id, placeholder=placeholder, original=original)
            )
        session.commit()
        return interview.id


def notes(session: Session, interview_id: int, kind: str | None = None) -> list[CoachingNote]:
    query = select(CoachingNote).where(CoachingNote.interview_id == interview_id)
    if kind is not None:
        query = query.where(CoachingNote.kind == kind)
    return list(session.exec(query.order_by(CoachingNote.id)).all())
