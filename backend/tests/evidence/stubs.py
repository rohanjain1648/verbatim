"""Test doubles and builders for the evidence tests (Task 8 extraction, Task 9 second opinion).

Import as `from .stubs import ...` (this folder is a package).
"""

import json
from pathlib import Path
from typing import Any, Literal

import httpx
from helpers import pt
from pydantic import BaseModel, SecretStr

from verbatim.config import Settings
from verbatim.db import init_db, make_engine
from verbatim.domain import CardKind, Level, ParsedTurn, Stance
from verbatim.evidence.extract import GroundedCard
from verbatim.llm.cache import Cache
from verbatim.llm.client import LlmClient
from verbatim.llm.prompts import load_prompt
from verbatim.llm.runlog import RunLogger
from verbatim.llm.scheduler import NoopScheduler
from verbatim.llm.schemas import CardDraft, ExtractOut, SecondOpinionOut
from verbatim.models import RunLog

STUB_MODEL = "stub-model"
STUB_PROMPT_VERSION = "9+stubhash"
STUB_SECOND_MODEL = "stub-second-model"


def draft(quote: str, turn_ids: list[int], **overrides: Any) -> CardDraft:
    """A CardDraft with sensible defaults; keyword arguments override any field."""
    fields: dict[str, Any] = {
        "hypothesis_code": "H1",
        "stance": Stance.SUPPORTS,
        "level": 4,
        "kinds": [CardKind.BEHAVIOUR],
        "rationale": "A specific past instance.",
        "confidence": 0.8,
    }
    fields.update(overrides)
    return CardDraft(quote=quote, turn_ids=list(turn_ids), **fields)


class StubRunLog:
    """Stands in for RunLogger: `last()` is the entry of the most recent stubbed call."""

    def __init__(self) -> None:
        self.entries: list[RunLog] = []

    def last(self) -> RunLog | None:
        return self.entries[-1] if self.entries else None


class StubClient:
    """A canned LlmClient: returns a fixed reply and records what the prompt was given.

    Like the real client it renders the real prompt with the variables it is handed, so a
    missing variable fails here too. For extraction, `cards` is returned (as ExtractOut) on
    every call; `per_call` (one list per call, the last repeating) overrides it. `replies`
    (one ready-made schema object per call, the last repeating) overrides both, for steps
    other than extraction. `error` is raised instead of answering.
    """

    def __init__(
        self,
        cards: list[CardDraft] | None = None,
        per_call: list[list[CardDraft]] | None = None,
        error: Exception | None = None,
        model: str = STUB_MODEL,
        prompt_version: str = STUB_PROMPT_VERSION,
        replies: list[BaseModel] | None = None,
    ) -> None:
        self._responses: list[list[CardDraft] | BaseModel]
        if replies is not None:
            self._responses = list(replies)
        else:
            self._responses = list(per_call) if per_call is not None else [cards or []]
        self._error = error
        self._model = model
        self._prompt_version = prompt_version
        self.runlog = StubRunLog()
        self.calls: list[dict[str, Any]] = []

    @property
    def last_variables(self) -> dict[str, Any]:
        return self.calls[-1]["variables"]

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
        call = {
            "role": role,
            "prompt_id": prompt_id,
            "variables": variables,
            "schema": schema,
            "content": content,
            "step": step,
            "interview_id": interview_id,
            "privacy_mode": privacy_mode,
            "rendered": load_prompt(prompt_id).render(variables),
        }
        self.calls.append(call)
        if self._error is not None:
            raise self._error
        response = self._responses[min(len(self.calls), len(self._responses)) - 1]
        self.runlog.entries.append(
            RunLog(
                step=step,
                provider="stub",
                model=self._model,
                prompt_version=self._prompt_version,
                interview_id=interview_id,
            )
        )
        if isinstance(response, BaseModel):
            assert isinstance(response, schema)
            return response
        assert schema is ExtractOut
        return ExtractOut(cards=list(response))


def stub_client(
    cards: list[CardDraft] | None = None,
    *,
    per_call: list[list[CardDraft]] | None = None,
    error: Exception | None = None,
    **kwargs: Any,
) -> StubClient:
    return StubClient(cards=cards, per_call=per_call, error=error, **kwargs)


def real_client(tmp_path: Path, reply: dict) -> tuple[LlmClient, list[int]]:
    """A real LlmClient on a fake Groq transport that always answers `reply` as JSON.

    Returns the client and a list that gets one item per request that reached the transport.
    """
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        body = json.loads(request.content)
        payload = {
            "id": "chatcmpl-1",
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

    engine = make_engine(tmp_path / "evidence.db")
    init_db(engine)
    client = LlmClient(
        Settings(_env_file=None, groq_api_key=SecretStr("gsk_fake")),
        NoopScheduler(),
        Cache(engine),
        RunLogger(engine),
        http_client_factory=lambda provider: httpx.Client(transport=httpx.MockTransport(handler)),
    )
    return client, calls


def second_out(level: int, stance: str | Stance, **overrides: Any) -> SecondOpinionOut:
    """A second grader's reply; keyword arguments override any field."""
    fields: dict[str, Any] = {
        "hypothesis_code": "H1",
        "confidence": 0.9,
        "rationale": "Independent regrade.",
    }
    fields.update(overrides)
    return SecondOpinionOut(level=level, stance=stance, **fields)


def stub_second(
    level: int,
    stance: str | Stance,
    *,
    model: str = STUB_SECOND_MODEL,
    replies: list[SecondOpinionOut] | None = None,
    **overrides: Any,
) -> StubClient:
    """A client whose second grader always answers `level`/`stance` (or `replies`, per call)."""
    return StubClient(
        replies=replies if replies is not None else [second_out(level, stance, **overrides)],
        model=model,
    )


def gc(
    level: int = 3,
    conf: float = 0.8,
    method: Literal["exact", "fuzzy"] = "exact",
    quote: str = "about 40 baguettes a day",
    llm_quote: str | None = None,
    *,
    stance: str | Stance = Stance.SUPPORTS,
    turn_idx: int = 1,
    char_start: int = 0,
    **overrides: Any,
) -> GroundedCard:
    """A GroundedCard with sensible defaults; `llm_quote` defaults to `quote`.

    The span is (turn_idx, char_start, char_start + len(quote)): vary `char_start` to build
    several distinct cards.
    """
    fields: dict[str, Any] = {
        "turn_ids": (turn_idx,),
        "char_end": char_start + len(quote),
        "hypothesis_code": "H1",
        "kinds": (CardKind.BEHAVIOUR,),
        "rationale": "A specific past instance.",
        "model": STUB_MODEL,
        "prompt_version": STUB_PROMPT_VERSION,
    }
    fields.update(overrides)
    return GroundedCard(
        quote=quote,
        llm_quote=quote if llm_quote is None else llm_quote,
        turn_idx=turn_idx,
        char_start=char_start,
        grounding_method=method,
        stance=Stance(stance),
        level=Level(level),
        confidence=conf,
        **fields,
    )


# Turn layout used by long_turns: even idx is the interviewer, odd idx the interviewee.
def tid_is_interviewee(tid: int) -> bool:
    """True when `tid` is an interviewee turn id of `long_turns(...)`."""
    return tid % 2 == 1


def long_turns(n: int, words: int = 60) -> list[ParsedTurn]:
    """`n` alternating turns (idx 0 interviewer, 1 interviewee, ...) of about `words` words."""
    turns = []
    for i in range(n):
        speaker = "interviewee" if tid_is_interviewee(i) else "interviewer"
        filler = " ".join(f"word{i}x{k}" for k in range(words))
        turns.append(pt(i, speaker, f"Turn {i} says: {filler}."))
    return turns
