"""Fixtures for the LLM layer: a counting fake OpenAI-compatible transport and a wired client."""

import json
from collections.abc import Callable, Iterator, Mapping

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import Engine

from verbatim.config import Settings
from verbatim.db import init_db, make_engine
from verbatim.llm.cache import Cache
from verbatim.llm.client import LlmClient
from verbatim.llm.runlog import RunLogger

GOOD_CONTENT = json.dumps({"translation": "hello"})


class FakeClock:
    """Deterministic clock: `sleep` only moves time forward and records the request.

    Callable like `time.monotonic`. Hand `sleep` (or `advance`) to code that would
    otherwise really wait, so a test covers minutes of backoff in no time.
    """

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.advance(seconds)


class FakeTransport(httpx.MockTransport):
    """OpenAI-shaped /chat/completions responder that counts and records calls.

    `contents` is the sequence of assistant messages to return (the last one repeats).
    `statuses` is the HTTP status of each call in turn (the last one repeats); it
    defaults to `[status]`.
    """

    def __init__(
        self,
        contents: list[str] | None = None,
        status: int = 200,
        headers: Mapping[str, str] | None = None,
        statuses: list[int] | None = None,
    ) -> None:
        self.contents = contents or [GOOD_CONTENT]
        self.statuses = statuses or [status]
        self.response_headers = dict(headers or {"x-ratelimit-remaining-tokens": "5000"})
        self.calls = 0
        self.requests: list[httpx.Request] = []
        self.bodies: list[dict] = []
        super().__init__(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        self.requests.append(request)
        body = json.loads(request.content)
        self.bodies.append(body)
        status = self.statuses[min(self.calls, len(self.statuses)) - 1]
        if status != 200:
            return httpx.Response(
                status,
                json={"error": {"message": "boom", "type": "server_error"}},
                headers=self.response_headers,
            )
        content = self.contents[min(self.calls, len(self.contents)) - 1]
        payload = {
            "id": f"chatcmpl-{self.calls}",
            "object": "chat.completion",
            "created": 1_700_000_000,
            "model": body.get("model", "fake"),
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150},
        }
        return httpx.Response(200, json=payload, headers=self.response_headers)


class ConnectErrorTransport(httpx.MockTransport):
    """A host that cannot be reached: every request fails to connect (Wi-Fi off, server down)."""

    def __init__(self) -> None:
        self.calls = 0
        super().__init__(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        raise httpx.ConnectError("connection refused", request=request)


class TransportSlot:
    """Lets the `client` fixture use whichever fake transport the test asked for.

    `transport` serves every provider; `by_provider` overrides it for named providers.
    """

    def __init__(self) -> None:
        self.transport: httpx.MockTransport = FakeTransport()
        self.by_provider: dict[str, httpx.MockTransport] = {}

    def for_provider(self, provider: str) -> httpx.MockTransport:
        return self.by_provider.get(provider, self.transport)


class RecordingScheduler:
    """SchedulerProtocol double that records the order of acquire / update calls."""

    def __init__(self) -> None:
        self.events: list[tuple] = []

    def acquire(self, provider: str, model: str, est_tokens: int) -> float:
        self.events.append(("acquire", provider, model, est_tokens))
        return 0.0

    def update_from_headers(
        self, provider: str, model: str, headers: Mapping[str, str]
    ) -> None:
        self.events.append(("update", provider, model, dict(headers)))


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = make_engine(tmp_path / "llm.db")
    init_db(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def slot() -> TransportSlot:
    return TransportSlot()


@pytest.fixture
def fake_transport(slot) -> FakeTransport:
    transport = FakeTransport()
    slot.transport = transport
    return transport


@pytest.fixture
def fake_transport_always_bad(slot) -> FakeTransport:
    transport = FakeTransport(contents=["not json"])
    slot.transport = transport
    return transport


@pytest.fixture
def scheduler() -> RecordingScheduler:
    return RecordingScheduler()


@pytest.fixture
def fake_clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def make_client(engine, slot, scheduler, fake_clock) -> Callable[..., LlmClient]:
    def _make(settings: Settings | None = None, **kwargs) -> LlmClient:
        settings = settings or Settings(_env_file=None, groq_api_key=SecretStr("gsk_fake"))
        def http_client(provider: str) -> httpx.Client:
            return httpx.Client(transport=slot.for_provider(provider))

        return LlmClient(
            settings,
            kwargs.pop("scheduler", scheduler),
            Cache(engine),
            RunLogger(engine),
            http_client_factory=http_client,
            sleep=kwargs.pop("sleep", fake_clock.sleep),  # backoff never really waits in tests
            **kwargs,
        )

    return _make


@pytest.fixture
def client(make_client) -> LlmClient:
    return make_client()


@pytest.fixture
def client_groq_429_forever(slot, make_client) -> LlmClient:
    """Groq always answers 429; the local Ollama server answers normally."""
    slot.by_provider["groq"] = FakeTransport(status=429)
    slot.by_provider["ollama"] = FakeTransport()
    return make_client()


@pytest.fixture
def client_no_network_except_localhost(slot, make_client) -> LlmClient:
    """Every remote host is unreachable (Wi-Fi off); only the local Ollama server answers."""
    slot.by_provider["groq"] = ConnectErrorTransport()
    slot.by_provider["ollama"] = FakeTransport()
    return make_client()
