"""Non-retryable provider errors, error wrapping and the per-call privacy override (Task 11a)."""

import httpx
import openai
import pytest
from pydantic import SecretStr

from verbatim.config import Settings
from verbatim.llm.client import LlmClient, LlmError, ProvidersExhausted
from verbatim.llm.schemas import TranslateOut

from .conftest import ConnectErrorTransport, FakeTransport

VARS = {"text": "bonjour"}
GROQ_FAST = "groq:llama-3.1-8b-instant"
OLLAMA_FAST = "ollama:llama3.2:3b"
KEY = "gsk_fake_key_do_not_leak"


def run(client: LlmClient, role="fast", step="t", **kwargs) -> TranslateOut:
    out = client.complete_json(role, "translate", VARS, TranslateOut, step=step, **kwargs)
    assert isinstance(out, TranslateOut)
    return out


def settings(**overrides) -> Settings:
    return Settings(_env_file=None, groq_api_key=SecretStr(KEY), **overrides)


def assert_clean(exc: BaseException) -> None:
    """No credentials, request/response objects or chained cause on an error."""
    for text in (str(exc), repr(exc), *map(str, exc.args)):
        assert "Bearer" not in text and KEY not in text and "authorization" not in text.lower()
        assert "Request" not in text and "Response" not in text and "://" not in text
    assert exc.__cause__ is None and exc.__context__ is None


# ------------------------------------------------------------------ 401 / 403 / 404 / 413


def test_401_falls_back_to_next_provider(slot, make_client, fake_clock):
    slot.by_provider["groq"] = FakeTransport(status=401)
    slot.by_provider["ollama"] = FakeTransport()
    client = make_client()
    assert run(client) == TranslateOut(translation="hello")
    assert slot.by_provider["groq"].calls == 1  # a bad key is not retried
    assert fake_clock.sleeps == []
    entry = client.runlog.last()
    assert (entry.provider, entry.fallback_from) == ("ollama", GROQ_FAST)


def test_413_falls_back(slot, make_client, fake_clock):
    slot.by_provider["groq"] = FakeTransport(status=413)
    slot.by_provider["ollama"] = FakeTransport()
    client = make_client()
    run(client)
    assert slot.by_provider["groq"].calls == 1 and fake_clock.sleeps == []
    entry = client.runlog.last()
    assert (entry.provider, entry.fallback_from) == ("ollama", GROQ_FAST)


def test_404_unpulled_ollama_model_exhausts_cleanly(slot, make_client):
    slot.by_provider["groq"] = ConnectErrorTransport()  # offline
    slot.by_provider["ollama"] = FakeTransport(status=404)  # the model was never pulled
    client = make_client()
    with pytest.raises(ProvidersExhausted) as caught:
        run(client, step="extract")
    message = str(caught.value)
    assert not isinstance(caught.value, openai.OpenAIError)
    assert "extract" in message
    assert f"{GROQ_FAST} (unreachable)" in message
    assert f"{OLLAMA_FAST} (model_not_found)" in message
    assert client.runlog.all() == []
    assert_clean(caught.value)


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        (401, "auth_failed"),
        (403, "forbidden"),
        (404, "model_not_found"),
        (413, "request_too_large"),
    ],
)
def test_each_non_retryable_status_has_a_fixed_reason_and_is_not_retried(
    slot, make_client, fake_clock, status, reason
):
    slot.by_provider["groq"] = FakeTransport(status=status)
    slot.by_provider["ollama"] = FakeTransport(status=status)
    with pytest.raises(ProvidersExhausted) as caught:
        run(make_client())
    assert f"{GROQ_FAST} ({reason})" in str(caught.value)
    assert f"{OLLAMA_FAST} ({reason})" in str(caught.value)
    assert slot.by_provider["groq"].calls == 1 and slot.by_provider["ollama"].calls == 1
    assert fake_clock.sleeps == []
    assert_clean(caught.value)


# ------------------------------------------------------------------ unexpected errors


def test_unexpected_sdk_error_wrapped_without_secrets(slot, make_client):
    def leaky(request: httpx.Request) -> httpx.Response:
        body = {"error": {"message": f"bad request for Bearer {KEY}", "type": "invalid"}}
        return httpx.Response(400, json=body, headers={"authorization": f"Bearer {KEY}"})

    slot.by_provider["groq"] = httpx.MockTransport(leaky)
    slot.by_provider["ollama"] = FakeTransport()
    client = make_client(byo_groq_key=KEY)
    with pytest.raises(LlmError) as caught:
        run(client)
    assert not isinstance(caught.value, openai.OpenAIError)
    assert GROQ_FAST in str(caught.value)  # says where it happened
    assert_clean(caught.value)
    assert slot.by_provider["ollama"].calls == 0  # a malformed request is not a capacity problem


@pytest.mark.parametrize(
    "boom",
    [
        openai.OpenAIError(f"unexpected, key was Bearer {KEY}"),
        httpx.ReadError(f"stream broke, Bearer {KEY}"),
    ],
    ids=["openai-error", "httpx-error"],
)
def test_any_other_sdk_or_http_error_is_wrapped_too(slot, make_client, monkeypatch, boom):
    client = make_client(byo_groq_key=KEY)

    def explode(*args, **kwargs):
        raise boom

    monkeypatch.setattr(client, "_network_call", explode)
    with pytest.raises(LlmError) as caught:
        run(client)
    assert not isinstance(caught.value, (openai.OpenAIError, httpx.HTTPError))
    assert_clean(caught.value)


def test_a_privacy_violation_still_surfaces_as_itself(slot, make_client, monkeypatch):
    from verbatim.llm.client import PrivacyViolation

    client = make_client()
    monkeypatch.setattr(LlmClient, "_api_key", lambda self, provider: "key")
    monkeypatch.setattr(
        "verbatim.llm.client.allowed_chain", lambda *a, **k: [("gemini", "gemini-2.5-flash")]
    )
    with pytest.raises(PrivacyViolation):
        run(client)


# ------------------------------------------------------------------ per-call privacy override


def test_project_sensitive_override_tightens(slot, make_client):
    slot.by_provider["groq"] = FakeTransport()
    slot.by_provider["ollama"] = FakeTransport()
    client = make_client(settings())  # Settings: standard mode, Groq key present
    run(client, privacy_mode="sensitive")
    assert slot.by_provider["groq"].calls == 0
    assert client.runlog.last().provider == "ollama"
    # complete_text takes the same override
    text = client.complete_text(
        "fast", "translate", {"text": "autre"}, step="t", privacy_mode="sensitive"
    )
    assert text and slot.by_provider["groq"].calls == 0 and slot.by_provider["ollama"].calls == 2
    # and without the override the same client still starts at Groq
    run(client)
    assert slot.by_provider["groq"].calls == 1


def test_standard_override_cannot_loosen_sensitive_settings(slot, make_client):
    slot.by_provider["groq"] = FakeTransport()
    slot.by_provider["ollama"] = FakeTransport()
    client = make_client(settings(privacy_mode="sensitive"))
    run(client, privacy_mode="standard")
    assert slot.by_provider["groq"].calls == 0
    assert client.runlog.last().provider == "ollama"
    client.complete_text("fast", "translate", {"text": "autre"}, step="t", privacy_mode="standard")
    assert slot.by_provider["groq"].calls == 0


def test_sensitive_override_still_lets_groq_serve_with_zero_retention_confirmed(slot, make_client):
    slot.by_provider["groq"] = FakeTransport()
    client = make_client(settings(groq_zdr_confirmed=True))
    run(client, privacy_mode="sensitive")
    assert client.runlog.last().provider == "groq"  # the sensitive rule itself allows it


@pytest.mark.parametrize("settings_mode", ["standard", "sensitive"])
@pytest.mark.parametrize("bad", ["Sensitive", "strict", " standard", ""])
def test_unknown_override_values_raise_before_any_network_call(
    slot, make_client, settings_mode, bad
):
    slot.transport = FakeTransport()
    client = make_client(settings(privacy_mode=settings_mode))
    with pytest.raises(ValueError, match="privacy_mode"):
        run(client, privacy_mode=bad)
    with pytest.raises(ValueError, match="privacy_mode"):
        client.complete_text("fast", "translate", VARS, step="t", privacy_mode=bad)
    assert slot.transport.calls == 0


def test_an_unknown_settings_mode_is_not_rescued_by_a_valid_override(slot, make_client):
    slot.transport = FakeTransport()
    s = settings()
    s.privacy_mode = "Sensitive"  # type: ignore[assignment]  # assignment skips validation
    client = make_client(s)
    with pytest.raises(ValueError, match="privacy_mode"):
        run(client, privacy_mode="standard")
    assert slot.transport.calls == 0


def test_the_override_applies_to_one_call_only(slot, make_client):
    slot.by_provider["groq"] = FakeTransport()
    slot.by_provider["ollama"] = FakeTransport()
    client = make_client(settings())
    run(client, privacy_mode="sensitive")
    assert client.settings.privacy_mode == "standard"  # Settings is never mutated
    client.complete_json("fast", "translate", {"text": "x"}, TranslateOut, step="t")
    assert slot.by_provider["groq"].calls == 1



# ------------------------------------------------------------------ Task 11b client fixes


def test_byo_key_never_inherits_operator_zdr(slot, make_client):
    # The operator confirmed zero retention for *their* Groq org; a visitor's key is another org.
    slot.by_provider["groq"] = FakeTransport()
    slot.by_provider["ollama"] = FakeTransport()
    sensitive_zdr = settings(privacy_mode="sensitive", groq_zdr_confirmed=True)
    client = make_client(sensitive_zdr, byo_groq_key="gsk_visitor")
    run(client)
    assert slot.by_provider["groq"].calls == 0
    assert client.runlog.last().provider == "ollama"
    # the per-call sensitive override fails closed the same way
    run(make_client(settings(groq_zdr_confirmed=True), byo_groq_key="gsk_v"), privacy_mode="sensitive")
    assert slot.by_provider["groq"].calls == 0
    # without a BYO key the operator's confirmation still applies
    run(make_client(sensitive_zdr), step="t2")
    assert slot.by_provider["groq"].calls == 1


class BadBodyTransport(httpx.MockTransport):
    """A 200 whose body is not a chat completion (a captive portal's HTML page, say)."""

    def __init__(self, body: bytes, content_type: str) -> None:
        self.calls = 0
        self.body, self.content_type = body, content_type
        super().__init__(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        return httpx.Response(200, content=self.body, headers={"content-type": self.content_type})


@pytest.mark.parametrize(
    ("body", "content_type"),
    [
        (b"<html><body>Log in to the hotel Wi-Fi</body></html>", "text/html"),
        (b'{"unexpected": "shape"}', "application/json"),
        (b'{"choices": "nope"}', "application/json"),
        (b"not json at all", "application/json"),
    ],
)
def test_a_200_that_is_not_a_chat_completion_is_a_clean_llm_error(
    slot, make_client, body, content_type
):
    slot.transport = BadBodyTransport(body, content_type)
    with pytest.raises(LlmError, match=r"unexpected provider failure \(bad response\)") as info:
        run(make_client())
    assert not isinstance(info.value, ProvidersExhausted)
    assert_clean(info.value)
    assert slot.transport.calls == 1  # not retried: it is not a capacity problem
