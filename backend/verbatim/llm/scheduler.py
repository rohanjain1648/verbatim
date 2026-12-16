"""Rate-limit-aware scheduler for the LLM client.

The client only depends on `SchedulerProtocol`, so the scheduler can be swapped without
touching the client. `Scheduler` keeps one token bucket per (provider, model), fed by the
rate-limit headers Groq sends back, and makes a call wait until its bucket has room.
"""

import math
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from threading import Lock
from typing import Protocol

# Longest a single call may be made to wait for a rate-limit window. A longer window (a spent
# daily quota, say) is not worth blocking on: the client falls back to the next model instead.
MAX_WAIT_S = 60.0


class RateLimitWindowTooLong(RuntimeError):
    """The (provider, model) is rate limited for longer than the scheduler is willing to wait."""


class SchedulerProtocol(Protocol):
    def acquire(self, provider: str, model: str, est_tokens: int) -> float:
        """Block until a call of about `est_tokens` may start; return the seconds waited.

        May raise `RateLimitWindowTooLong` instead of sleeping for an unreasonably long time.
        """
        ...

    def update_from_headers(self, provider: str, model: str, headers: Mapping[str, str]) -> None:
        """Feed a provider's rate-limit response headers back into the scheduler."""
        ...


class NoopScheduler:
    """Never waits and learns nothing. Used where rate limits do not matter (tests, Ollama)."""

    def acquire(self, provider: str, model: str, est_tokens: int) -> float:
        return 0.0

    def update_from_headers(self, provider: str, model: str, headers: Mapping[str, str]) -> None:
        return None


def estimate_tokens(text: str) -> int:
    """Cheap token estimate (about four characters per token) for budgeting and scheduling."""
    return math.ceil(len(text) / 4)


# ------------------------------------------------------------------ header parsing

_NUM = r"(\d+(?:\.\d+)?)"
# Go-style durations as Groq writes them: "6s", "1m2.5s", "120ms", "2m0s", "1h2m3s".
_DURATION = re.compile(rf"^(?:{_NUM}h)?(?:{_NUM}m(?!s))?(?:{_NUM}s)?(?:{_NUM}ms)?$")


def _finite(value: float) -> float | None:
    return value if math.isfinite(value) and value >= 0 else None


def parse_duration(raw: str) -> float | None:
    """Seconds in a rate-limit reset header ("6s", "1m2.5s", "120ms"), or None if unreadable."""
    raw = raw.strip()
    match = _DURATION.match(raw)
    if match and any(group is not None for group in match.groups()):
        hours, minutes, seconds, millis = (float(g or 0) for g in match.groups())
        return _finite(hours * 3600 + minutes * 60 + seconds + millis / 1000)
    try:
        return _finite(float(raw))  # a bare number of seconds
    except ValueError:
        return None


def retry_after_seconds(headers: Mapping[str, str]) -> float | None:
    """The `retry-after` header as seconds (int or float), or None if absent or not numeric."""
    raw = {k.lower(): v for k, v in headers.items()}.get("retry-after")
    if raw is None:
        return None
    try:
        return _finite(float(raw))
    except ValueError:
        return None  # an HTTP-date form: not worth parsing, the backoff covers it


def _parse_count(raw: str | None) -> float | None:
    if raw is None:
        return None
    try:
        return _finite(float(raw))
    except ValueError:
        return None


def _duration_header(headers: Mapping[str, str], name: str) -> float | None:
    raw = headers.get(name)
    return parse_duration(raw) if raw is not None else None


# ------------------------------------------------------------------ the scheduler


@dataclass
class _Bucket:
    """What is known about one (provider, model). None means "not known"."""

    remaining_tokens: float | None = None
    tokens_reset_at: float | None = None
    remaining_requests: float | None = None
    requests_reset_at: float | None = None
    blocked_until: float | None = None


class Scheduler:
    """Token bucket per (provider, model), driven by Groq's rate-limit headers.

    `clock` and `sleep` are injectable so tests can run on a fake clock without waiting.
    """

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        max_wait_s: float = MAX_WAIT_S,
    ) -> None:
        self._clock = clock
        self._sleep = sleep
        self._max_wait_s = max_wait_s
        self._buckets: dict[tuple[str, str], _Bucket] = {}
        self._lock = Lock()

    def acquire(self, provider: str, model: str, est_tokens: int) -> float:
        """Wait until the bucket has room for `est_tokens`; return the seconds waited."""
        with self._lock:
            bucket = self._buckets.setdefault((provider, model), _Bucket())
            wait = self._wait_needed(bucket, est_tokens)
        if wait > self._max_wait_s:
            raise RateLimitWindowTooLong(
                f"{provider}:{model} is rate limited for {wait:.0f}s (more than "
                f"{self._max_wait_s:.0f}s)"
            )
        if wait > 0:
            self._sleep(wait)
        with self._lock:
            self._forget_elapsed(bucket)
            # Count this call against the window until the response headers say what is left.
            if bucket.remaining_tokens is not None:
                bucket.remaining_tokens -= est_tokens
            if bucket.remaining_requests is not None:
                bucket.remaining_requests -= 1
        return wait

    def update_from_headers(self, provider: str, model: str, headers: Mapping[str, str]) -> None:
        """Record the `x-ratelimit-*` and `retry-after` headers; unreadable values are ignored."""
        h = {k.lower(): v for k, v in headers.items()}
        retry_after = retry_after_seconds(h)
        with self._lock:
            bucket = self._buckets.setdefault((provider, model), _Bucket())
            now = self._clock()
            remaining_tokens = _parse_count(h.get("x-ratelimit-remaining-tokens"))
            if remaining_tokens is not None:
                bucket.remaining_tokens = remaining_tokens
            tokens_reset = _duration_header(h, "x-ratelimit-reset-tokens")
            if tokens_reset is not None:
                bucket.tokens_reset_at = now + tokens_reset
            remaining_requests = _parse_count(h.get("x-ratelimit-remaining-requests"))
            if remaining_requests is not None:
                bucket.remaining_requests = remaining_requests
            requests_reset = _duration_header(h, "x-ratelimit-reset-requests")
            if requests_reset is not None:
                bucket.requests_reset_at = now + requests_reset
            if retry_after is not None:
                bucket.blocked_until = now + retry_after

    # ------------------------------------------------------------------ internals (lock held)

    def _forget_elapsed(self, bucket: _Bucket) -> None:
        """Drop whatever a window that has already reset said: it no longer applies."""
        now = self._clock()
        if bucket.tokens_reset_at is not None and bucket.tokens_reset_at <= now:
            bucket.remaining_tokens = bucket.tokens_reset_at = None
        if bucket.requests_reset_at is not None and bucket.requests_reset_at <= now:
            bucket.remaining_requests = bucket.requests_reset_at = None
        if bucket.blocked_until is not None and bucket.blocked_until <= now:
            bucket.blocked_until = None

    def _wait_needed(self, bucket: _Bucket, est_tokens: int) -> float:
        self._forget_elapsed(bucket)
        now = self._clock()
        wait = 0.0
        if bucket.blocked_until is not None:
            wait = max(wait, bucket.blocked_until - now)
        if (
            bucket.remaining_tokens is not None
            and bucket.tokens_reset_at is not None
            and est_tokens > bucket.remaining_tokens
        ):
            wait = max(wait, bucket.tokens_reset_at - now)
        if (
            bucket.remaining_requests is not None
            and bucket.requests_reset_at is not None
            and bucket.remaining_requests < 1
        ):
            wait = max(wait, bucket.requests_reset_at - now)
        return wait
