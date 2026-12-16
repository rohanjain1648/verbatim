"""OpenAI-compatible LLM client with privacy routing, caching and a run log.

One client covers Groq, Ollama and the optional providers. Privacy routing happens in
`providers.allowed_chain`, before any network call, and is checked again in `_network_call`.

Failure policy, per (provider, model) in chain order:
- HTTP 429 or 5xx: retry the same model after 1s, 2s, 4s (longer if `retry-after` says so),
  then fall back to the next entry, logging `fallback_from` on the call that succeeds.
- Connection error or timeout: no retries; that provider is skipped for the rest of the call.
  This is the offline case: with Wi-Fi off only Ollama answers.
- HTTP 401, 403, 404 or 413: the model is unusable for this call (bad key, no access, model not
  pulled, request too big). No retries; fall back to the next entry like a connection error.
- Any other SDK or HTTP error (a 400, say) is a bug in the request, not a capacity problem: no
  fallback, and it is raised as `LlmError`, never as the raw SDK exception.
- An HTTP 200 whose body is not a chat completion (a captive portal's HTML page, say): no retry,
  no fallback, `LlmError("... unexpected provider failure (bad response)")`.
- Nothing left in the chain: `ProvidersExhausted`.
Invalid JSON is not a transport failure: it gets one repair call on the same model.

No raw `openai.*` or `httpx.*` exception leaves `complete_json` / `complete_text`: they carry the
request (and its Authorization header), so every error raised here is built outside the handler
that caught the SDK's, with a message of fixed vocabulary and no cause or context attached.

A call may tighten the privacy mode (`privacy_mode="sensitive"`) but never loosen it. With a
bring-your-own Groq key, `groq_zdr_confirmed` is ignored: the operator's confirmation is not the
visitor's.
"""

import json
import re
import time
from collections.abc import Callable
from typing import Any

import httpx
import openai
from pydantic import BaseModel, ValidationError

from verbatim.config import Settings
from verbatim.llm.cache import Cache, cache_key
from verbatim.llm.prompts import Prompt, load_prompt
from verbatim.llm.providers import REGISTRY, Content, PrivacyMode, Role, allowed_chain
from verbatim.llm.runlog import RunLogger
from verbatim.llm.scheduler import (
    MAX_WAIT_S,
    RateLimitWindowTooLong,
    SchedulerProtocol,
    estimate_tokens,
    retry_after_seconds,
)

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_FENCE = re.compile(r"^```[a-zA-Z]*\s*\n(.*?)\n?```\s*$", re.DOTALL)
_REQUEST_TIMEOUT_S = 120.0
_BACKOFF_S = (1.0, 2.0, 4.0)  # sleeps before each retry of the same model
# HTTP statuses that mean "this (provider, model) cannot serve the call", with the reason shown.
UNUSABLE_STATUS = {
    401: "auth_failed",
    403: "forbidden",
    404: "model_not_found",
    413: "request_too_large",
}
_PRIVACY_MODES = ("standard", "sensitive")

Messages = list[dict[str, str]]


class LlmError(RuntimeError):
    """Base class for LLM layer errors."""


class LlmOutputError(LlmError):
    """The model's output failed validation, even after one repair call."""


class LlmUnavailableError(LlmError):
    """No provider is allowed (or configured) for this role and content."""


class ProvidersExhausted(LlmUnavailableError):
    """Every allowed (provider, model) failed or was unreachable.

    The message names only the step and the providers/models tried, with a short fixed-vocabulary
    reason each. Request and response objects (which carry the Authorization header) are never
    included, and the exception is raised with no cause or context attached.
    """


class PrivacyViolation(LlmError):
    """Interview content was about to go to a provider that trains on its inputs."""


class _BadResponse(Exception):
    """Internal: an HTTP 200 whose body is not a chat completion (a captive portal, a proxy)."""


class _ModelUnavailable(Exception):
    """Internal: one (provider, model) is given up on. `reason` is a fixed-vocabulary string."""

    def __init__(self, reason: str, *, provider_down: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.provider_down = provider_down  # unreachable: skip the provider's other models too


def _clean(text: str) -> str:
    """Drop reasoning blocks some models emit and unwrap a ```json fence."""
    text = _THINK.sub("", text).strip()
    fenced = _FENCE.match(text)
    return fenced.group(1).strip() if fenced else text


def _completion_text(raw: Any) -> tuple[str, Any]:
    """(text, usage) of a raw chat-completion response, or `_BadResponse`.

    A 200 is not proof of a completion: a captive portal or a proxy can answer with HTML or with
    JSON of another shape. A valid completion has at least one choice whose content is a string
    (or null, read as ""); anything else is a bad response, raised with no context attached.
    """
    bad = False
    text, usage = "", None
    try:
        completion = raw.parse()
        choices = getattr(completion, "choices", None)
        if not isinstance(choices, list) or not choices:
            bad = True
        else:
            content = choices[0].message.content
            usage = completion.usage
            if content is not None and not isinstance(content, str):
                bad = True
            text = content or ""
    except (ValueError, TypeError, AttributeError, KeyError, IndexError, openai.OpenAIError):
        bad = True
    if bad:
        raise _BadResponse()
    return text, usage


def effective_privacy_mode(configured: str, override: str | None) -> PrivacyMode:
    """The mode a call runs in: "sensitive" if the configured mode or the override says so.

    An override can only tighten: "standard" never loosens a sensitive configuration. A value
    that is not a known mode fails closed with ValueError, from either side, so a typo cannot
    slip into a weaker chain.
    """
    for mode in (configured, override):
        if mode is not None and mode not in _PRIVACY_MODES:
            raise ValueError(f"unknown privacy_mode: {mode!r}")
    if "sensitive" in (configured, override):
        return "sensitive"
    return "standard"


def _error_summary(exc: ValidationError) -> str:
    """Short description of a validation failure that never echoes the model's output."""
    errors = exc.errors(include_input=False, include_url=False, include_context=False)
    return "; ".join(f"{'.'.join(map(str, e['loc'])) or 'output'}: {e['msg']}" for e in errors)[:500]


class LlmClient:
    def __init__(
        self,
        settings: Settings,
        scheduler: SchedulerProtocol,
        cache: Cache,
        runlog: RunLogger,
        byo_groq_key: str | None = None,
        http_client_factory: Callable[[str], httpx.Client] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.settings = settings
        self.scheduler = scheduler
        self.cache = cache
        self.runlog = runlog
        self._byo_groq_key = byo_groq_key  # held in memory only: never logged or persisted
        self._http_client_factory = http_client_factory
        self._sleep = sleep  # backoff between retries of one model; tests inject a fake
        self._sdk_clients: dict[str, openai.OpenAI] = {}

    # ------------------------------------------------------------------ public API

    def complete_json(
        self,
        role: Role,
        prompt_id: str,
        variables: dict[str, Any],
        schema: type[BaseModel],
        content: Content = "interview",
        *,
        step: str,
        interview_id: int | None = None,
        privacy_mode: str | None = None,
    ) -> BaseModel:
        """Run a prompt and return its output validated against `schema`.

        Invalid output gets one repair call (with the validation error), then
        `LlmOutputError`. `privacy_mode` can only tighten the configured mode (see
        `_effective_privacy_mode`).
        """
        result = self._complete(
            "json", role, prompt_id, variables, schema, content, step, interview_id, privacy_mode
        )
        assert isinstance(result, BaseModel)
        return result

    def complete_text(
        self,
        role: Role,
        prompt_id: str,
        variables: dict[str, Any],
        content: Content = "interview",
        *,
        step: str,
        interview_id: int | None = None,
        privacy_mode: str | None = None,
    ) -> str:
        """Run a prompt and return the model's plain-text reply. `privacy_mode` only tightens."""
        result = self._complete(
            "text", role, prompt_id, variables, None, content, step, interview_id, privacy_mode
        )
        assert isinstance(result, str)
        return result

    # ------------------------------------------------------------------ routing

    def _api_key(self, provider: str) -> str | None:
        if provider == "groq":
            if self._byo_groq_key:
                return self._byo_groq_key
            key = self.settings.groq_api_key
            return key.get_secret_value() if key else None
        if provider == "ollama":
            return "ollama"  # the local server ignores the key, but the SDK requires one
        return None  # optional providers have no credentials plumbed in yet

    def _effective_privacy_mode(self, override: str | None) -> PrivacyMode:
        return effective_privacy_mode(self.settings.privacy_mode, override)

    def _chain(
        self, role: Role, content: Content, privacy_mode: str | None = None
    ) -> list[tuple[str, str]]:
        s = self.settings
        # The operator's zero-retention confirmation covers the operator's Groq organisation only.
        # A bring-your-own key belongs to someone else's, so it never inherits it (fail closed).
        zdr_confirmed = s.groq_zdr_confirmed and not self._byo_groq_key
        chain = allowed_chain(
            role,
            self._effective_privacy_mode(privacy_mode),
            zdr_confirmed,
            content,
            s.allow_training_providers_for_non_personal,
        )
        return [(p, m) for p, m in chain if self._api_key(p)]

    def _sdk(self, provider: str) -> openai.OpenAI:
        if provider not in self._sdk_clients:
            base_url = (
                self.settings.ollama_base_url if provider == "ollama" else REGISTRY[provider].base_url
            )
            http_client = self._http_client_factory(provider) if self._http_client_factory else None
            self._sdk_clients[provider] = openai.OpenAI(
                base_url=base_url,
                api_key=self._api_key(provider),
                http_client=http_client,
                timeout=_REQUEST_TIMEOUT_S,
                max_retries=0,  # retry policy lives in `_call_with_backoff`
            )
        return self._sdk_clients[provider]

    # ------------------------------------------------------------------ the call loop

    def _complete(
        self,
        kind: str,
        role: Role,
        prompt_id: str,
        variables: dict[str, Any],
        schema: type[BaseModel] | None,
        content: Content,
        step: str,
        interview_id: int | None,
        privacy_mode: str | None,
    ) -> BaseModel | str:
        prompt = load_prompt(prompt_id)
        messages: Messages = [
            {"role": "system", "content": prompt.system},
            {"role": "user", "content": prompt.render(variables)},
        ]
        chain = self._chain(role, content, privacy_mode)
        if not chain:
            raise LlmUnavailableError(f"no provider is allowed or configured for {role}/{content}")
        failures: list[str] = []
        down: set[str] = set()
        fallback_from: str | None = None
        for provider, model in chain:
            if provider in down:
                continue
            try:
                return self._complete_on(
                    provider,
                    model,
                    kind,
                    prompt,
                    messages,
                    variables,
                    schema,
                    content,
                    step,
                    interview_id,
                    fallback_from,
                )
            except _ModelUnavailable as unavailable:
                label = f"{provider}:{model}"
                failures.append(f"{label} ({unavailable.reason})")
                fallback_from = label
                if unavailable.provider_down:
                    down.add(provider)
        # Raised here, outside every handler, so no HTTP exception rides along as cause/context.
        raise ProvidersExhausted(f"{step}: all providers exhausted: {'; '.join(failures)}")

    def _complete_on(
        self,
        provider: str,
        model: str,
        kind: str,
        prompt: Prompt,
        messages: Messages,
        variables: dict[str, Any],
        schema: type[BaseModel] | None,
        content: Content,
        step: str,
        interview_id: int | None,
        fallback_from: str | None,
    ) -> BaseModel | str:
        key = cache_key(step, prompt.version, model, variables)
        cached = self._cache_lookup(key, kind, schema)
        if cached is not None:
            self.runlog.log(
                step, provider, model, prompt.version, 0, 0, 0, True, fallback_from, interview_id
            )
            return cached

        def call(msgs: Messages) -> str:
            text, tokens_in, tokens_out, latency_ms = self._call_with_backoff(
                provider, model, msgs, kind == "json", content
            )
            self.runlog.log(
                step,
                provider,
                model,
                prompt.version,
                tokens_in,
                tokens_out,
                latency_ms,
                False,
                fallback_from,
                interview_id,
            )
            return text

        text = call(messages)
        if kind == "text":
            result: BaseModel | str = _THINK.sub("", text).strip()
            self.cache.put(key, {"kind": "text", "data": result})
            return result

        assert schema is not None
        try:
            result = schema.model_validate_json(_clean(text))
        except ValidationError as first_error:
            repair = [
                *messages,
                {"role": "assistant", "content": text},
                {"role": "user", "content": self._repair_request(schema, first_error)},
            ]
            try:
                result = schema.model_validate_json(_clean(call(repair)))
            except ValidationError as second_error:
                raise LlmOutputError(
                    f"{step}: output failed schema validation after one repair "
                    f"({_error_summary(second_error)})"
                ) from None
        self.cache.put(key, {"kind": "json", "data": result.model_dump(mode="json")})
        return result

    # ------------------------------------------------------------------ helpers

    def _cache_lookup(
        self, key: str, kind: str, schema: type[BaseModel] | None
    ) -> BaseModel | str | None:
        hit = self.cache.get(key)
        if not hit or hit.get("kind") != kind:
            return None
        if kind == "text":
            data = hit.get("data")
            return data if isinstance(data, str) else None
        assert schema is not None
        try:
            return schema.model_validate(hit.get("data"))
        except ValidationError:
            return None  # stale entry from an older schema: treat as a miss

    @staticmethod
    def _repair_request(schema: type[BaseModel], error: ValidationError) -> str:
        return (
            "Return valid JSON for this schema. Your previous reply failed validation: "
            f"{_error_summary(error)}\n\nSchema:\n{json.dumps(schema.model_json_schema())}\n\n"
            "Reply with only the corrected JSON object."
        )

    def _call_with_backoff(
        self, provider: str, model: str, messages: Messages, json_mode: bool, content: Content
    ) -> tuple[str, int, int, int]:
        """`_network_call`, retried on 429/5xx with backoff.

        Gives up on the model with `_ModelUnavailable`. Anything else the SDK raises becomes an
        `LlmError`, built outside the `except` blocks so that no request or response object
        (they carry the Authorization header) rides along as `__context__`.
        """
        for attempt in range(len(_BACKOFF_S) + 1):
            unexpected: str | None = None
            retry_after: float | None = None
            status = 0
            try:
                return self._network_call(provider, model, messages, json_mode, content)
            except (openai.APIConnectionError, httpx.ConnectError):
                raise _ModelUnavailable("unreachable", provider_down=True) from None
            except RateLimitWindowTooLong:
                raise _ModelUnavailable("rate-limit window too long") from None
            except _BadResponse:
                unexpected = "bad response"  # not a capacity problem: no retry, no fallback
            except openai.APIStatusError as exc:
                status = exc.status_code
                if status in UNUSABLE_STATUS:
                    raise _ModelUnavailable(UNUSABLE_STATUS[status]) from None
                if status != 429 and status < 500:
                    unexpected = f"HTTP {status}"  # not a capacity problem: do not hide it
                retry_after = retry_after_seconds(exc.response.headers)
            except (openai.OpenAIError, httpx.HTTPError):
                unexpected = "SDK error"
            # `exc` is gone here: only the status code and the retry-after number are kept.
            if unexpected is not None:
                raise LlmError(f"{provider}:{model}: unexpected provider failure ({unexpected})")
            if retry_after is not None and retry_after > MAX_WAIT_S:
                raise _ModelUnavailable(f"HTTP {status}, retry-after too long")
            if attempt == len(_BACKOFF_S):
                raise _ModelUnavailable(f"HTTP {status} after {attempt + 1} attempts")
            self._sleep(max(_BACKOFF_S[attempt], retry_after or 0.0))
        raise AssertionError("unreachable: the last attempt always returns or raises")

    def _network_call(
        self, provider: str, model: str, messages: Messages, json_mode: bool, content: Content
    ) -> tuple[str, int, int, int]:
        """One chat completion. Returns (text, tokens_in, tokens_out, latency_ms)."""
        # Defence in depth: `allowed_chain` already filters, but this is the one place a request
        # leaves the process, so it checks again. A chain bug must not leak interview content,
        # and anything but known non-personal content is treated as interview content.
        if content != "non_personal" and REGISTRY[provider].trains_on_inputs:
            raise PrivacyViolation(f"refusing to send {content!r} content to {provider}")
        extra: dict[str, Any] = {}
        if json_mode and REGISTRY[provider].json_mode:
            extra["response_format"] = {"type": "json_object"}
        est_tokens = estimate_tokens("".join(m["content"] for m in messages))
        self.scheduler.acquire(provider, model, est_tokens)
        started = time.perf_counter()
        try:
            raw = self._sdk(provider).chat.completions.with_raw_response.create(
                model=model, messages=messages, temperature=0, **extra
            )
        except openai.APIStatusError as exc:
            self.scheduler.update_from_headers(provider, model, exc.response.headers)
            raise
        latency_ms = round((time.perf_counter() - started) * 1000)
        self.scheduler.update_from_headers(provider, model, raw.headers)
        text, usage = _completion_text(raw)
        prompt_tokens = getattr(usage, "prompt_tokens", None)
        completion_tokens = getattr(usage, "completion_tokens", None)
        tokens_in = prompt_tokens if isinstance(prompt_tokens, int) else est_tokens
        tokens_out = (
            completion_tokens if isinstance(completion_tokens, int) else estimate_tokens(text)
        )
        return text, tokens_in, tokens_out, latency_ms
