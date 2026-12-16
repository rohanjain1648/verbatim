"""FastAPI dependencies that build the shared LLM client (Task 11a)."""

import logging
from collections.abc import Iterator
from typing import Annotated

import httpx
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine
from sqlmodel import Session, select

from verbatim import db
from verbatim.api import deps
from verbatim.api.deps import get_llm_client, get_scheduler
from verbatim.config import Settings
from verbatim.llm.client import LlmClient
from verbatim.llm.scheduler import NoopScheduler, Scheduler
from verbatim.llm.schemas import TranslateOut
from verbatim.models import LlmCache, RunLog

ENV_KEY = "gsk_env_key"
BYO_KEY = "gsk_byo_key_do_not_leak"


class GroqRecorder(httpx.MockTransport):
    """Answers chat completions like Groq would and remembers who asked."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        super().__init__(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        payload = {
            "id": "chatcmpl-1",
            "object": "chat.completion",
            "created": 1_700_000_000,
            "model": "fake",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": '{"translation": "hello"}'},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        }
        return httpx.Response(200, json=payload)

    @property
    def authorizations(self) -> list[str]:
        return [r.headers["authorization"] for r in self.requests]


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = db.make_engine(tmp_path / "deps.db")
    db.init_db(eng)
    yield eng
    eng.dispose()


@pytest.fixture(autouse=True)
def wired(monkeypatch, engine) -> None:
    """The process-wide state the dependencies read, pointed at a throwaway setup."""
    settings = Settings(_env_file=None, groq_api_key=SecretStr(ENV_KEY))
    monkeypatch.setattr(deps, "get_settings", lambda: settings)
    monkeypatch.setattr(db, "engine_for_request", lambda request: engine)
    monkeypatch.setattr(deps, "_scheduler", None)  # a fresh singleton for each test


@pytest.fixture
def groq(monkeypatch) -> GroqRecorder:
    """Every LlmClient the dependency builds talks to a recorder instead of the network."""
    recorder = GroqRecorder()

    class Offline(LlmClient):
        def __init__(self, *args, **kwargs) -> None:
            kwargs["http_client_factory"] = lambda provider: httpx.Client(transport=recorder)
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(deps, "LlmClient", Offline)
    return recorder


def probe_app(seen: list[LlmClient] | None = None) -> FastAPI:
    app = FastAPI()

    @app.get("/probe")
    def probe(client: Annotated[LlmClient, Depends(get_llm_client)]) -> dict[str, str]:
        if seen is not None:
            seen.append(client)
        return {}

    @app.get("/translate")
    def translate(
        client: Annotated[LlmClient, Depends(get_llm_client)], text: str = "bonjour"
    ) -> dict[str, str]:
        out = client.complete_json("fast", "translate", {"text": text}, TranslateOut, step="t")
        assert isinstance(out, TranslateOut)
        return {"translation": out.translation}

    return app


# ------------------------------------------------------------------ the scheduler singleton


def test_get_scheduler_is_one_real_scheduler_per_process():
    first = get_scheduler()
    assert isinstance(first, Scheduler) and not isinstance(first, NoopScheduler)
    assert get_scheduler() is first


# ------------------------------------------------------------------ the client dependency


def test_llm_client_dependency_builds_with_shared_scheduler(engine):
    seen: list[LlmClient] = []
    http = TestClient(probe_app(seen))
    assert http.get("/probe").status_code == 200
    assert http.get("/probe").status_code == 200
    first, second = seen
    assert isinstance(first, LlmClient) and first is not second  # a client for each request
    assert first.scheduler is second.scheduler is get_scheduler()  # one shared scheduler
    assert first.settings is deps.get_settings()
    # The cache and the run log are bound to the request's database.
    first.cache.put("k", {"kind": "text", "data": "v"})
    first.runlog.log("step", "groq", "m", "v1", 1, 2, 3, False)
    with Session(engine) as session:
        assert session.get(LlmCache, "k") is not None
        assert [r.step for r in session.exec(select(RunLog)).all()] == ["step"]


def test_the_database_comes_from_engine_for_request(monkeypatch, tmp_path):
    other = db.make_engine(tmp_path / "other.db")
    db.init_db(other)
    requested: list[object] = []

    def hosted(request):
        requested.append(request)
        return other

    monkeypatch.setattr(db, "engine_for_request", hosted)  # hosted mode swaps this seam
    seen: list[LlmClient] = []
    TestClient(probe_app(seen)).get("/probe")
    assert len(requested) == 1
    seen[0].runlog.log("step", "groq", "m", "v1", 1, 2, 3, False)
    with Session(other) as session:
        assert len(session.exec(select(RunLog)).all()) == 1
    other.dispose()


def test_dependencies_can_be_overridden_in_tests():
    app = probe_app(seen := [])
    stub_scheduler = NoopScheduler()
    app.dependency_overrides[get_scheduler] = lambda: stub_scheduler
    TestClient(app).get("/probe")
    assert seen[0].scheduler is stub_scheduler

    sentinel = object()
    app.dependency_overrides[get_llm_client] = lambda: sentinel
    seen.clear()
    TestClient(app).get("/probe")
    assert seen == [sentinel]


# ------------------------------------------------------------------ the bring-your-own key


def test_byo_key_header_used_and_not_logged(groq, engine, caplog):
    caplog.set_level(logging.DEBUG)
    response = TestClient(probe_app()).get("/translate", headers={"X-Groq-Key": BYO_KEY})
    assert response.status_code == 200 and response.json() == {"translation": "hello"}
    assert groq.authorizations == [f"Bearer {BYO_KEY}"]  # the header beats the configured key
    assert caplog.records  # logging was captured, so the absence below means something
    for record in caplog.records:
        assert BYO_KEY not in record.getMessage()
        assert BYO_KEY not in str(record.args) and BYO_KEY not in str(record.__dict__)
    assert BYO_KEY not in caplog.text and BYO_KEY not in response.text
    # never persisted either: not in any table of the request's database
    dump = "\n".join(engine.raw_connection().driver_connection.iterdump())
    assert BYO_KEY not in dump


def test_without_the_header_the_configured_key_is_used(groq):
    TestClient(probe_app()).get("/translate")
    assert groq.authorizations == [f"Bearer {ENV_KEY}"]


def test_a_blank_header_is_not_a_key(groq):
    TestClient(probe_app()).get("/translate", headers={"X-Groq-Key": "   "})
    assert groq.authorizations == [f"Bearer {ENV_KEY}"]


def test_the_key_is_per_request_not_remembered(groq):
    http = TestClient(probe_app())
    http.get("/translate", params={"text": "a"}, headers={"X-Groq-Key": BYO_KEY})
    http.get("/translate", params={"text": "b"})  # different text: not a cache hit
    assert groq.authorizations == [f"Bearer {BYO_KEY}", f"Bearer {ENV_KEY}"]
