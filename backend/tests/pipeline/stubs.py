"""Test doubles for the per-interview pipeline (Task 11b): a canned LLM that reads its prompt.

`canned_reply(prompt_id, rendered)` answers from the rendered user prompt alone, so the same
logic serves the `PipelineStub` (handed to the graph in place of an LlmClient) and the fake
Groq transport behind a real LlmClient. Import as `from pipeline.stubs import ...`.
"""

import json
import re
from collections.abc import Callable
from typing import Any

import httpx
from evidence.stubs import StubRunLog
from pydantic import BaseModel
from sqlalchemy import Engine
from sqlmodel import Session

from verbatim.llm.prompts import PROMPT_IDS, load_prompt
from verbatim.models import Hypothesis, Interview, Project, RunLog

STRONG_MODEL = "stub-strong"
SECOND_MODEL = "stub-second"
CARD_CONFIDENCE = 0.5  # under second_opinion_conf, so the second opinion has work to do

_LINE = re.compile(r"^\[(\d+)\] (?:(INTERVIEWER|INTERVIEWEE|UNKNOWN): )?(.*)$", re.MULTILINE)


def _turn_lines(rendered: str) -> list[tuple[int, str | None, str]]:
    return [(int(i), speaker, text) for i, speaker, text in _LINE.findall(rendered)]


def _guess(text: str) -> str:
    """The canned labeller: "Hmm..." is unplaceable, a question is the interviewer's."""
    if text.startswith("Hmm"):
        return "unknown"
    return "interviewer" if "?" in text else "interviewee"


def canned_reply(prompt_id: str, rendered: str) -> dict[str, Any]:
    """A plausible model reply for `prompt_id`, computed from the rendered user prompt."""
    lines = _turn_lines(rendered)
    if prompt_id == "speaker_label":
        return {
            "labels": [
                {
                    "idx": i,
                    "speaker": _guess(text),
                    "confidence": 0.8,
                }
                for i, _, text in lines
            ]
        }
    if prompt_id == "extract_cards":
        cards = []
        for i, speaker, text in lines:
            if speaker == "INTERVIEWER":
                continue
            cards.append(
                {
                    "quote": " ".join(text.split()[:8]),
                    "turn_ids": [i],
                    "hypothesis": "H1",
                    "stance": "supports",
                    "level": 4,
                    "kinds": ["behaviour"],
                    "rationale": "A specific past instance.",
                    "confidence": CARD_CONFIDENCE,
                }
            )
        return {"cards": cards}
    if prompt_id == "second_opinion":
        return {
            "hypothesis": "H1",
            "stance": "supports",
            "level": 4,
            "confidence": 0.9,
            "rationale": "Independent regrade.",
        }
    if prompt_id == "classify_questions":  # coaching: every question is fine
        return {
            "classifications": [
                {"idx": i, "flags": [], "reason": "", "rewrite": None} for i, _, _ in lines
            ]
        }
    if prompt_id == "followup_check":  # coaching: no follow-up was missed
        candidates = re.findall(r"^\[candidate (\d+)\]$", rendered, re.MULTILINE)
        return {
            "checks": [
                {
                    "turn_idx": int(i),
                    "missed": False,
                    "quote": "",
                    "why": "",
                    "suggested_followup": None,
                }
                for i in candidates
            ]
        }
    raise AssertionError(f"the pipeline should not call {prompt_id!r}")


class PipelineStub:
    """Stands in for LlmClient in the graph: canned replies, every prompt recorded.

    `errors` maps a step name to exceptions raised (one per call, in order) before answering.
    """

    def __init__(
        self,
        errors: dict[str, list[Exception]] | None = None,
        second_reply: dict[str, Any] | None = None,
    ) -> None:
        self.errors = {step: list(excs) for step, excs in (errors or {}).items()}
        self.second_reply = second_reply
        self.runlog = StubRunLog()
        self.calls: list[dict[str, Any]] = []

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
        prompt = load_prompt(prompt_id)
        rendered = prompt.render(variables)
        self.calls.append(
            {
                "role": role,
                "prompt_id": prompt_id,
                "step": step,
                "content": content,
                "interview_id": interview_id,
                "privacy_mode": privacy_mode,
                "text": f"{prompt.system}\n{rendered}",
            }
        )
        if self.errors.get(step):
            raise self.errors[step].pop(0)
        model = SECOND_MODEL if role == "second" else STRONG_MODEL
        self.runlog.entries.append(
            RunLog(step=step, provider="stub", model=model, prompt_version=prompt.version)
        )
        if prompt_id == "second_opinion" and self.second_reply is not None:
            return schema.model_validate(self.second_reply)
        return schema.model_validate(canned_reply(prompt_id, rendered))

    def steps(self) -> list[str]:
        return [call["step"] for call in self.calls]

    def all_prompt_text(self) -> list[str]:
        return [call["text"] for call in self.calls]


_SYSTEMS = {load_prompt(pid).system: pid for pid in PROMPT_IDS}


def fake_groq(requests: list[dict[str, Any]]) -> Callable[[str], httpx.Client]:
    """An http_client_factory for a real LlmClient: Groq answers with `canned_reply`.

    Each request's JSON body is appended to `requests`.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append(body)
        system, user = body["messages"][0]["content"], body["messages"][1]["content"]
        reply = canned_reply(_SYSTEMS[system], user)
        payload = {
            "id": f"chatcmpl-{len(requests)}",
            "object": "chat.completion",
            "created": 1_700_000_000,
            "model": body["model"],
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": json.dumps(reply)},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
        }
        return httpx.Response(200, json=payload)

    return lambda provider: httpx.Client(transport=httpx.MockTransport(handler))


# ------------------------------------------------------------------ database builders


def make_project(
    engine: Engine,
    *,
    privacy_mode: str = "standard",
    interviewer_name: str | None = "Rohan",
    hypotheses: tuple[tuple[str, str, str], ...] = (
        ("H1", "Bakers lose sales when the corner shop is closed", "problem"),
    ),
) -> int:
    """A project with its hypotheses (code, statement, type); returns the project id."""
    with Session(engine) as session:
        project = Project(
            name="Fournil",
            idea="Bread subscriptions",
            segments=["bakers"],
            privacy_mode=privacy_mode,
            interviewer_name=interviewer_name,
        )
        session.add(project)
        session.commit()
        for code, statement, type_ in hypotheses:
            session.add(
                Hypothesis(project_id=project.id, code=code, statement=statement, type=type_)
            )
        session.commit()
        assert project.id is not None
        return project.id


def make_interview(engine: Engine, project_id: int, **fields: Any) -> int:
    values: dict[str, Any] = {"pseudonym": "P1", "segment": "bakers", "source_type": "vtt"}
    values.update(fields)
    with Session(engine) as session:
        interview = Interview(project_id=project_id, **values)
        session.add(interview)
        session.commit()
        assert interview.id is not None
        return interview.id
