import json

import openai
import pytest
from pydantic import SecretStr
from sqlmodel import Session, select

from verbatim.config import Settings
from verbatim.llm.cache import Cache
from verbatim.llm.client import LlmClient, LlmOutputError, LlmUnavailableError, ProvidersExhausted
from verbatim.llm.runlog import RunLogger
from verbatim.llm.scheduler import NoopScheduler
from verbatim.llm.schemas import TranslateOut
from verbatim.models import LlmCache, RunLog

from .conftest import FakeTransport

TRANSLATE_VARS = {"text": "bonjour"}


def test_cache_hit_skips_network_and_logs_zero_tokens(fake_transport, client):
    a = client.complete_json("fast", "translate", TRANSLATE_VARS, TranslateOut, step="translate")
    b = client.complete_json("fast", "translate", TRANSLATE_VARS, TranslateOut, step="translate")
    assert a == b and fake_transport.calls == 1 and client.runlog.last().cache_hit is True
    assert (client.runlog.last().tokens_in, client.runlog.last().tokens_out) == (0, 0)


def test_cache_miss_logs_usage_provider_model_and_interview(fake_transport, client, engine):
    out = client.complete_json(
        "fast", "translate", TRANSLATE_VARS, TranslateOut, step="translate", interview_id=9
    )
    assert out == TranslateOut(translation="hello")
    entry = client.runlog.last()
    assert (entry.step, entry.provider, entry.model) == (
        "translate",
        "groq",
        "llama-3.1-8b-instant",
    )
    assert (entry.tokens_in, entry.tokens_out, entry.cache_hit) == (120, 30, False)
    assert entry.prompt_version and entry.interview_id == 9 and entry.fallback_from is None
    with Session(engine) as s:
        assert len(s.exec(select(RunLog)).all()) == 1


def test_different_variables_are_different_cache_entries(fake_transport, client):
    client.complete_json("fast", "translate", {"text": "a"}, TranslateOut, step="translate")
    client.complete_json("fast", "translate", {"text": "b"}, TranslateOut, step="translate")
    assert fake_transport.calls == 2


def test_invalid_json_repairs_once_then_raises(fake_transport_always_bad, client):
    with pytest.raises(LlmOutputError):
        client.complete_json("fast", "translate", {"text": "x"}, TranslateOut, step="t")
    assert fake_transport_always_bad.calls == 2
    assert len(client.runlog.all()) == 2


def test_repair_call_carries_the_error_and_schema_and_can_succeed(slot, make_client):
    slot.transport = FakeTransport(contents=["oops", json.dumps({"translation": "fixed"})])
    out = make_client().complete_json("fast", "translate", {"text": "x"}, TranslateOut, step="t")
    assert out.translation == "fixed" and slot.transport.calls == 2
    repair = slot.transport.bodies[1]["messages"]
    assert repair[-2] == {"role": "assistant", "content": "oops"}
    assert "Return valid JSON for this schema" in repair[-1]["content"]
    assert "translation" in repair[-1]["content"]


def test_failed_output_is_not_cached(slot, make_client):
    slot.transport = FakeTransport(contents=["bad", "bad", json.dumps({"translation": "ok"})])
    client = make_client()
    with pytest.raises(LlmOutputError):
        client.complete_json("fast", "translate", {"text": "x"}, TranslateOut, step="t")
    out = client.complete_json("fast", "translate", {"text": "x"}, TranslateOut, step="t")
    assert out.translation == "ok" and slot.transport.calls == 3


def test_schema_violation_triggers_repair(slot, make_client):
    slot.transport = FakeTransport(
        contents=[json.dumps({"wrong": 1}), json.dumps({"translation": "ok"})]
    )
    out = make_client().complete_json("fast", "translate", {"text": "x"}, TranslateOut, step="t")
    assert out.translation == "ok" and slot.transport.calls == 2


def test_fenced_json_and_think_blocks_are_tolerated(slot, make_client):
    slot.transport = FakeTransport(
        contents=['<think>hmm {not json}</think>\n```json\n{"translation": "yes"}\n```']
    )
    out = make_client().complete_json("fast", "translate", {"text": "x"}, TranslateOut, step="t")
    assert out.translation == "yes" and slot.transport.calls == 1


def test_json_calls_use_json_mode_and_text_calls_do_not(fake_transport, client):
    client.complete_json("fast", "translate", {"text": "a"}, TranslateOut, step="t")
    assert fake_transport.bodies[0]["response_format"] == {"type": "json_object"}
    assert fake_transport.bodies[0]["model"] == "llama-3.1-8b-instant"
    client.complete_text("fast", "translate", {"text": "b"}, step="t")
    assert "response_format" not in fake_transport.bodies[1]


def test_complete_text_returns_str_and_caches(slot, make_client):
    slot.transport = FakeTransport(contents=["plain words"])
    client = make_client()
    assert client.complete_text("fast", "translate", {"text": "a"}, step="t") == "plain words"
    assert client.complete_text("fast", "translate", {"text": "a"}, step="t") == "plain words"
    assert slot.transport.calls == 1 and client.runlog.last().cache_hit is True


def test_prompt_is_rendered_into_system_and_user_messages(fake_transport, client):
    client.complete_json(
        "fast", "translate", {"text": "bonjour tout le monde"}, TranslateOut, step="t"
    )
    messages = fake_transport.bodies[0]["messages"]
    assert [m["role"] for m in messages] == ["system", "user"]
    assert "bonjour tout le monde" in messages[1]["content"]


def test_scheduler_is_acquired_before_and_updated_after_each_call(
    fake_transport, client, scheduler
):
    client.complete_json("fast", "translate", {"text": "a"}, TranslateOut, step="t")
    assert [e[0] for e in scheduler.events] == ["acquire", "update"]
    assert scheduler.events[0][1:3] == ("groq", "llama-3.1-8b-instant")
    assert scheduler.events[0][3] > 0
    assert scheduler.events[1][3]["x-ratelimit-remaining-tokens"] == "5000"
    client.complete_json("fast", "translate", {"text": "a"}, TranslateOut, step="t")
    assert len(scheduler.events) == 2  # cache hit: no scheduler traffic


def test_standard_mode_calls_groq_with_the_configured_key(fake_transport, client):
    client.complete_json("fast", "translate", {"text": "a"}, TranslateOut, step="t")
    req = fake_transport.requests[0]
    assert req.url.host == "api.groq.com" and req.url.path.endswith("/chat/completions")
    assert req.headers["authorization"] == "Bearer gsk_fake"


def test_without_a_groq_key_the_chain_starts_at_ollama(fake_transport, make_client):
    client = make_client(Settings(_env_file=None, groq_api_key=None))
    client.complete_json("fast", "translate", {"text": "a"}, TranslateOut, step="t")
    assert fake_transport.requests[0].url.host == "localhost"
    assert client.runlog.last().provider == "ollama"
    assert client.runlog.last().model == "llama3.2:3b"


BYO_KEY = "gsk_byo_secret"


def stored_rows_as_text(engine) -> tuple[int, str]:
    """Every RunLog and LlmCache row, serialised, plus how many rows there are."""
    with Session(engine) as s:
        rows = [*s.exec(select(RunLog)).all(), *s.exec(select(LlmCache)).all()]
    return len(rows), json.dumps([r.model_dump(mode="json") for r in rows])


def test_byo_groq_key_enables_groq_and_is_sent_but_never_persisted(
    fake_transport, make_client, engine
):
    client = make_client(Settings(_env_file=None, groq_api_key=None), byo_groq_key=BYO_KEY)
    client.complete_json("fast", "translate", {"text": "a"}, TranslateOut, step="t")
    req = fake_transport.requests[0]
    assert req.url.host == "api.groq.com"
    assert req.headers["authorization"] == f"Bearer {BYO_KEY}"  # the key is used...
    assert BYO_KEY not in req.content.decode()  # ...only as a header, never in the prompt
    n_rows, stored = stored_rows_as_text(engine)
    assert n_rows == 2  # one RunLog row and one LlmCache row were written
    assert BYO_KEY not in stored  # ...and never persisted
    assert BYO_KEY not in repr(client.runlog.all())


def test_byo_key_is_absent_from_output_errors_and_persisted_rows(
    fake_transport_always_bad, make_client, engine
):
    client = make_client(Settings(_env_file=None, groq_api_key=None), byo_groq_key=BYO_KEY)
    with pytest.raises(LlmOutputError) as caught:
        client.complete_json("fast", "translate", {"text": "a"}, TranslateOut, step="t")
    assert BYO_KEY not in str(caught.value) and BYO_KEY not in repr(caught.value)
    n_rows, stored = stored_rows_as_text(engine)
    assert n_rows == 2 and BYO_KEY not in stored  # both attempts logged, nothing cached


def test_byo_key_is_absent_from_unavailable_errors(fake_transport, make_client, monkeypatch):
    client = make_client(Settings(_env_file=None, groq_api_key=None), byo_groq_key=BYO_KEY)
    monkeypatch.setattr("verbatim.llm.client.allowed_chain", lambda *a, **k: [])
    with pytest.raises(LlmUnavailableError) as caught:
        client.complete_text("fast", "translate", {"text": "a"}, step="t")
    assert BYO_KEY not in str(caught.value) and fake_transport.calls == 0


def test_sensitive_mode_never_calls_groq_even_with_a_key(fake_transport, make_client):
    settings = Settings(
        _env_file=None, groq_api_key=SecretStr("gsk_fake"), privacy_mode="sensitive"
    )
    make_client(settings).complete_json("fast", "translate", {"text": "a"}, TranslateOut, step="t")
    req = fake_transport.requests[0]
    assert req.url.host == "localhost"
    assert "gsk_fake" not in req.headers["authorization"]


def test_sensitive_mode_with_zdr_confirmed_uses_groq(fake_transport, make_client):
    settings = Settings(
        _env_file=None,
        groq_api_key=SecretStr("gsk_fake"),
        privacy_mode="sensitive",
        groq_zdr_confirmed=True,
    )
    make_client(settings).complete_json("fast", "translate", {"text": "a"}, TranslateOut, step="t")
    assert fake_transport.requests[0].url.host == "api.groq.com"


def test_ollama_base_url_comes_from_settings(fake_transport, make_client):
    settings = Settings(_env_file=None, ollama_base_url="http://gpu-box:11434/v1")
    make_client(settings).complete_json("fast", "translate", {"text": "a"}, TranslateOut, step="t")
    assert fake_transport.requests[0].url.host == "gpu-box"


def test_persistent_http_errors_raise_providers_exhausted_and_log_nothing(slot, make_client):
    slot.transport = FakeTransport(status=429)
    client = make_client()
    with pytest.raises(ProvidersExhausted):
        client.complete_json("fast", "translate", {"text": "a"}, TranslateOut, step="t")
    assert slot.transport.calls == 8  # 4 tries on each of groq and ollama: no hidden SDK retries
    assert client.runlog.all() == []


def test_error_response_headers_still_reach_the_scheduler(slot, make_client, scheduler):
    slot.transport = FakeTransport(status=429, headers={"retry-after": "7"})
    with pytest.raises(ProvidersExhausted):
        make_client().complete_json("fast", "translate", {"text": "a"}, TranslateOut, step="t")
    assert [e[0] for e in scheduler.events[:2]] == ["acquire", "update"]
    updates = [e for e in scheduler.events if e[0] == "update"]
    assert len(updates) == 8 and all(e[3]["retry-after"] == "7" for e in updates)


def test_an_empty_chain_raises_unavailable(fake_transport, make_client, monkeypatch):
    client = make_client()
    monkeypatch.setattr("verbatim.llm.client.allowed_chain", lambda *a, **k: [])
    with pytest.raises(LlmUnavailableError):
        client.complete_text("fast", "translate", {"text": "a"}, step="t")
    assert fake_transport.calls == 0


def test_unrecognised_privacy_mode_fails_closed_before_any_network_call(
    fake_transport, make_client
):
    settings = Settings(_env_file=None, groq_api_key=SecretStr("gsk_fake"))
    settings.privacy_mode = "Sensitive"  # type: ignore[assignment]  # assignment skips validation
    with pytest.raises(ValueError, match="privacy_mode"):
        make_client(settings).complete_json("fast", "translate", {"text": "a"}, TranslateOut, step="t")
    assert fake_transport.calls == 0


def test_sdk_client_is_built_per_provider_against_the_right_endpoint(engine):
    settings = Settings(
        _env_file=None,
        groq_api_key=SecretStr("gsk_x"),
        ollama_base_url="http://gpu-box:11434/v1",
    )
    client = LlmClient(settings, NoopScheduler(), Cache(engine), RunLogger(engine))
    groq = client._sdk("groq")  # default http client: building it touches no network
    assert isinstance(groq, openai.OpenAI) and client._sdk("groq") is groq
    assert str(groq.base_url) == "https://api.groq.com/openai/v1/"
    assert groq.api_key == "gsk_x" and groq.max_retries == 0
    assert str(client._sdk("ollama").base_url) == "http://gpu-box:11434/v1/"
