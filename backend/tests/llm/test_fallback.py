"""Backoff, fallback and exhaustion in the LLM client (Task 6)."""

import json

import httpx
import openai
import pytest
from pydantic import SecretStr

from verbatim.config import Settings
from verbatim.llm.client import (
    LlmClient,
    LlmError,
    LlmUnavailableError,
    PrivacyViolation,
    ProvidersExhausted,
)
from verbatim.llm.scheduler import Scheduler
from verbatim.llm.schemas import TranslateOut

from .conftest import ConnectErrorTransport, FakeTransport

VARS = {"text": "bonjour"}
GROQ_FAST = "groq:llama-3.1-8b-instant"
KEY = "gsk_fake_key_do_not_leak"


def run(client: LlmClient, role="fast", step="t") -> TranslateOut:
    out = client.complete_json(role, "translate", VARS, TranslateOut, step=step)
    assert isinstance(out, TranslateOut)
    return out


def sensitive_settings() -> Settings:
    return Settings(_env_file=None, groq_api_key=SecretStr(KEY), privacy_mode="sensitive")


# ------------------------------------------------------------------ backoff on the same model


def test_rate_limit_retries_the_same_model_with_1_2_4_second_backoff(
    slot, make_client, fake_clock
):
    slot.by_provider["groq"] = FakeTransport(statuses=[429, 503, 429, 200])
    client = make_client()
    assert run(client) == TranslateOut(translation="hello")
    assert fake_clock.sleeps == [1.0, 2.0, 4.0]
    assert slot.by_provider["groq"].calls == 4
    entry = client.runlog.last()
    assert (entry.provider, entry.fallback_from) == ("groq", None)  # no fallback needed


def test_server_errors_are_retried_like_rate_limits(slot, make_client, fake_clock):
    slot.by_provider["groq"] = FakeTransport(statuses=[500, 502, 200])
    run(make_client())
    assert fake_clock.sleeps == [1.0, 2.0] and slot.by_provider["groq"].calls == 3


def test_retry_after_is_honoured_when_larger_than_the_backoff(slot, make_client, fake_clock):
    slot.by_provider["groq"] = FakeTransport(statuses=[429, 429, 200], headers={"retry-after": "7"})
    run(make_client())
    assert fake_clock.sleeps == [7.0, 7.0]  # 7 > 1 and 7 > 2


def test_retry_after_smaller_than_the_backoff_does_not_shorten_it(slot, make_client, fake_clock):
    slot.by_provider["groq"] = FakeTransport(
        statuses=[429, 429, 200], headers={"retry-after": "0.5"}
    )
    run(make_client())
    assert fake_clock.sleeps == [1.0, 2.0]


def test_a_retry_after_beyond_the_cap_falls_back_at_once(slot, make_client, fake_clock):
    slot.by_provider["groq"] = FakeTransport(status=429, headers={"retry-after": "3600"})
    slot.by_provider["ollama"] = FakeTransport()
    client = make_client()
    run(client)
    assert slot.by_provider["groq"].calls == 1 and fake_clock.sleeps == []
    assert client.runlog.last().provider == "ollama"


def test_other_client_errors_are_not_retried_or_fallen_back_from(slot, make_client, fake_clock):
    slot.by_provider["groq"] = FakeTransport(status=400)
    slot.by_provider["ollama"] = FakeTransport()
    client = make_client()
    with pytest.raises(LlmError) as caught:
        run(client)
    assert not isinstance(caught.value, openai.OpenAIError)  # wrapped: no raw SDK exception
    assert slot.by_provider["groq"].calls == 1 and slot.by_provider["ollama"].calls == 0
    assert fake_clock.sleeps == [] and client.runlog.all() == []


def test_the_scheduler_hears_about_every_attempt(slot, make_client, scheduler):
    slot.by_provider["groq"] = FakeTransport(statuses=[429, 200], headers={"retry-after": "3"})
    run(make_client())
    assert [e[0] for e in scheduler.events] == ["acquire", "update", "acquire", "update"]
    assert scheduler.events[1][3]["retry-after"] == "3"


def test_real_scheduler_and_backoff_share_one_clock_without_double_waiting(
    slot, make_client, fake_clock
):
    slot.by_provider["groq"] = FakeTransport(statuses=[429, 200], headers={"retry-after": "7"})
    sched = Scheduler(clock=fake_clock, sleep=fake_clock.sleep)
    run(make_client(scheduler=sched))
    assert fake_clock.sleeps == [7.0]  # the scheduler finds the 7s already served


def test_a_scheduler_refusal_skips_the_model_without_calling_it(slot, make_client, fake_clock):
    sched = Scheduler(clock=fake_clock, sleep=fake_clock.sleep, max_wait_s=60)
    sched.update_from_headers("groq", "llama-3.1-8b-instant", {"retry-after": "1200"})
    slot.by_provider["groq"] = FakeTransport()
    slot.by_provider["ollama"] = FakeTransport()
    client = make_client(scheduler=sched)
    run(client)
    assert slot.by_provider["groq"].calls == 0 and fake_clock.sleeps == []
    entry = client.runlog.last()
    assert (entry.provider, entry.fallback_from) == ("ollama", GROQ_FAST)


# ------------------------------------------------------------------ fallback down the chain


def test_exhausting_a_model_falls_back_and_logs_where_from(
    client_groq_429_forever, slot, fake_clock
):
    out = run(client_groq_429_forever, role="strong", step="extract")
    assert out == TranslateOut(translation="hello")
    assert slot.by_provider["groq"].calls == 4  # first try + three retries
    assert slot.by_provider["ollama"].calls == 1
    assert fake_clock.sleeps == [1.0, 2.0, 4.0]
    entries = client_groq_429_forever.runlog.all()
    assert [(e.provider, e.model) for e in entries] == [("ollama", "qwen3:8b")]
    assert entries[0].fallback_from == "groq:openai/gpt-oss-120b"
    assert entries[0].cache_hit is False and entries[0].tokens_in == 120


def test_the_fallback_call_uses_the_fallback_providers_model_and_credentials(
    client_groq_429_forever, slot
):
    run(client_groq_429_forever)
    groq_req = slot.by_provider["groq"].requests[0]
    ollama_req = slot.by_provider["ollama"].requests[0]
    assert groq_req.url.host == "api.groq.com" and ollama_req.url.host == "localhost"
    assert slot.by_provider["ollama"].bodies[0]["model"] == "llama3.2:3b"
    assert KEY not in ollama_req.headers["authorization"]  # the Groq key never goes to Ollama


def test_the_next_call_after_a_fallback_still_tries_groq_first(client_groq_429_forever, slot):
    run(client_groq_429_forever)
    client_groq_429_forever.complete_json(
        "fast", "translate", {"text": "autre"}, TranslateOut, step="t"
    )
    assert slot.by_provider["groq"].calls == 8  # a fresh request starts at the top of the chain


def test_connection_error_marks_the_provider_exhausted_without_backoff(
    client_no_network_except_localhost, slot, fake_clock
):
    run(client_no_network_except_localhost)
    assert slot.by_provider["groq"].calls == 1  # no retries when the host is unreachable
    assert fake_clock.sleeps == []
    entry = client_no_network_except_localhost.runlog.last()
    assert (entry.provider, entry.fallback_from) == ("ollama", GROQ_FAST)


def test_sdk_connection_errors_count_the_same_as_raw_httpx_ones(slot, make_client, monkeypatch):
    slot.by_provider["ollama"] = FakeTransport()
    client = make_client()
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")

    def refuse(provider, *args, **kwargs):
        if provider == "groq":
            raise httpx.ConnectError("no route", request=request)
        return original(provider, *args, **kwargs)

    original = client._network_call
    monkeypatch.setattr(client, "_network_call", refuse)
    run(client)
    assert client.runlog.last().provider == "ollama"


def test_a_timeout_is_treated_as_unreachable(slot, make_client, fake_clock):
    class Hang(httpx.MockTransport):
        def __init__(self) -> None:
            self.calls = 0
            super().__init__(self._handle)

        def _handle(self, request):
            self.calls += 1
            raise httpx.ReadTimeout("slow", request=request)

    slot.by_provider["groq"] = Hang()
    slot.by_provider["ollama"] = FakeTransport()
    client = make_client()
    run(client)
    assert slot.by_provider["groq"].calls == 1 and fake_clock.sleeps == []
    assert client.runlog.last().provider == "ollama"


def test_invalid_json_is_repaired_on_the_same_provider_not_fallen_back_from(slot, make_client):
    slot.by_provider["groq"] = FakeTransport(
        contents=["oops", json.dumps({"translation": "fixed"})]
    )
    slot.by_provider["ollama"] = FakeTransport()
    client = make_client()
    assert run(client).translation == "fixed"
    assert slot.by_provider["groq"].calls == 2 and slot.by_provider["ollama"].calls == 0
    assert {e.provider for e in client.runlog.all()} == {"groq"}
    assert {e.fallback_from for e in client.runlog.all()} == {None}


def test_a_repair_call_that_is_rate_limited_backs_off_too(slot, make_client, fake_clock):
    slot.by_provider["groq"] = FakeTransport(
        contents=["oops", json.dumps({"translation": "fixed"})], statuses=[200, 429, 200]
    )
    assert run(make_client()).translation == "fixed"
    assert fake_clock.sleeps == [1.0]


# ------------------------------------------------------------------ exhaustion


def test_everything_down_raises_providers_exhausted_naming_the_step_and_models(
    slot, make_client, fake_clock
):
    slot.by_provider["groq"] = FakeTransport(status=503)
    slot.by_provider["ollama"] = FakeTransport(status=429)
    client = make_client()
    with pytest.raises(ProvidersExhausted) as caught:
        run(client, step="extract")
    message = str(caught.value)
    assert isinstance(caught.value, LlmUnavailableError)
    assert "extract" in message and GROQ_FAST in message and "ollama:llama3.2:3b" in message
    assert fake_clock.sleeps == [1.0, 2.0, 4.0] * 2
    assert client.runlog.all() == []


def test_offline_and_ollama_not_running_raises_providers_exhausted(slot, make_client, fake_clock):
    slot.by_provider["groq"] = ConnectErrorTransport()
    slot.by_provider["ollama"] = ConnectErrorTransport()
    with pytest.raises(ProvidersExhausted, match="ollama"):
        run(make_client())
    assert fake_clock.sleeps == []


def test_exhaustion_message_and_repr_never_carry_credentials_or_http_objects(slot, make_client):
    slot.by_provider["groq"] = FakeTransport(status=429, headers={"retry-after": "2"})
    slot.by_provider["ollama"] = FakeTransport(status=503)
    client = make_client(byo_groq_key=KEY)
    with pytest.raises(ProvidersExhausted) as caught:
        run(client)
    exc = caught.value
    for text in (str(exc), repr(exc), *map(str, exc.args)):
        assert "Bearer" not in text and KEY not in text and "authorization" not in text.lower()
        assert "Request" not in text and "Response" not in text and "://" not in text
    # raised outside the handlers, so no request/response-carrying exception rides along
    assert exc.__cause__ is None and exc.__context__ is None


def test_exhaustion_from_a_connection_error_is_equally_clean(slot, make_client):
    slot.by_provider["groq"] = ConnectErrorTransport()
    slot.by_provider["ollama"] = ConnectErrorTransport()
    with pytest.raises(ProvidersExhausted) as caught:
        run(make_client(byo_groq_key=KEY))
    assert "Bearer" not in str(caught.value) and KEY not in str(caught.value)
    assert caught.value.__cause__ is None and caught.value.__context__ is None


def test_sensitive_mode_exhausts_on_ollama_alone_and_never_touches_groq(slot, make_client):
    slot.by_provider["groq"] = FakeTransport()
    slot.by_provider["ollama"] = FakeTransport(status=503)
    with pytest.raises(ProvidersExhausted) as caught:
        run(make_client(sensitive_settings()))
    assert slot.by_provider["groq"].calls == 0 and "groq" not in str(caught.value)


# ------------------------------------------------------------------ privacy in the fallback path


def test_interview_content_only_ever_reaches_groq_and_ollama_hosts(slot, make_client):
    settings = Settings(
        _env_file=None,
        groq_api_key=SecretStr(KEY),
        allow_training_providers_for_non_personal=True,  # must never matter for interviews
    )
    slot.transport = FakeTransport(status=429)
    client = make_client(settings)
    with pytest.raises(ProvidersExhausted):
        client.complete_json("fast", "translate", VARS, TranslateOut, "interview", step="t")
    hosts = {r.url.host for r in slot.transport.requests}
    assert hosts == {"api.groq.com", "localhost"}


def test_network_unit_refuses_a_training_provider_for_interview_content(slot, make_client):
    slot.transport = FakeTransport()
    client = make_client()
    messages = [{"role": "user", "content": "hi"}]
    for provider in ("gemini", "mistral", "openrouter"):
        with pytest.raises(PrivacyViolation, match=provider):
            client._network_call(provider, "m", messages, False, "interview")
    assert slot.transport.calls == 0


def test_network_unit_fails_closed_on_an_unrecognised_content_kind(slot, make_client):
    slot.transport = FakeTransport()
    messages = [{"role": "user", "content": "hi"}]
    client = make_client()
    with pytest.raises(PrivacyViolation):
        client._network_call("gemini", "m", messages, False, "Interview")  # type: ignore[arg-type]
    assert slot.transport.calls == 0


def test_a_chain_bug_cannot_leak_interview_content(slot, make_client, monkeypatch):
    slot.transport = FakeTransport()
    client = make_client()
    monkeypatch.setattr(LlmClient, "_api_key", lambda self, provider: "key")
    monkeypatch.setattr(
        "verbatim.llm.client.allowed_chain", lambda *a, **k: [("gemini", "gemini-2.5-flash")]
    )
    with pytest.raises(PrivacyViolation):
        client.complete_json("fast", "translate", VARS, TranslateOut, "interview", step="t")
    assert slot.transport.calls == 0
    assert client.scheduler.events == []  # refused before the scheduler was even asked


def test_the_guard_does_not_get_in_the_way_of_non_personal_content(
    slot, make_client, monkeypatch
):
    slot.by_provider["gemini"] = FakeTransport()
    client = make_client()
    monkeypatch.setattr(LlmClient, "_api_key", lambda self, provider: "key")
    messages = [{"role": "user", "content": "generic text"}]
    text, *_ = client._network_call("gemini", "gemini-2.5-flash", messages, False, "non_personal")
    assert text
    assert slot.by_provider["gemini"].calls == 1
