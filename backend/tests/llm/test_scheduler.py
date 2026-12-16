import pytest

from verbatim.llm.scheduler import (
    RateLimitWindowTooLong,
    Scheduler,
    parse_duration,
    retry_after_seconds,
)
from verbatim.llm.schemas import TranslateOut

# Task 8 defines ExtractOut and the extract_cards prompt. Until then the "extract" fallback
# scenario runs the same client path with TranslateOut and the translate prompt.
VARS = {"text": "bonjour"}


@pytest.fixture
def sched(fake_clock) -> Scheduler:
    return Scheduler(clock=fake_clock, sleep=fake_clock.sleep)


# ------------------------------------------------------------------ header parsing


@pytest.mark.parametrize(
    ("raw", "seconds"),
    [
        ("6s", 6.0),
        ("1m2.5s", 62.5),
        ("120ms", 0.12),
        ("2m0s", 120.0),
        ("0s", 0.0),
        ("7.66s", 7.66),
        ("1h2m3s", 3723.0),
        ("1s500ms", 1.5),
        ("12", 12.0),  # bare number: seconds
        (" 6s ", 6.0),
    ],
)
def test_parse_duration_understands_groq_reset_formats(raw, seconds):
    assert parse_duration(raw) == pytest.approx(seconds)


@pytest.mark.parametrize("raw", ["", "soon", "s", "5x", "-3s", "nan", "inf", "1m-2s"])
def test_parse_duration_rejects_garbage(raw):
    assert parse_duration(raw) is None


def test_retry_after_is_seconds_int_or_float_and_case_insensitive():
    assert retry_after_seconds({"retry-after": "7"}) == 7.0
    assert retry_after_seconds({"Retry-After": "2.5"}) == 2.5
    assert retry_after_seconds({}) is None
    assert retry_after_seconds({"retry-after": "Wed, 21 Oct 2026 07:28:00 GMT"}) is None
    assert retry_after_seconds({"retry-after": "-1"}) is None
    assert retry_after_seconds({"retry-after": "inf"}) is None


# ------------------------------------------------------------------ the token bucket


def test_bucket_waits_until_reset(fake_clock):
    s = Scheduler(clock=fake_clock, sleep=fake_clock.sleep)
    s.update_from_headers(
        "groq", "m", {"x-ratelimit-remaining-tokens": "100", "x-ratelimit-reset-tokens": "6s"}
    )
    assert s.acquire("groq", "m", 500) == pytest.approx(6.0)


def test_acquire_really_sleeps_through_the_injected_sleep(sched, fake_clock):
    sched.update_from_headers(
        "groq", "m", {"x-ratelimit-remaining-tokens": "100", "x-ratelimit-reset-tokens": "6s"}
    )
    sched.acquire("groq", "m", 500)
    assert fake_clock.sleeps == [pytest.approx(6.0)]
    assert fake_clock() == pytest.approx(6.0)


def test_default_sleep_and_clock_are_the_real_ones():
    s = Scheduler()
    assert s.acquire("groq", "m", 10) == 0.0  # nothing known yet: no wait, no sleep


def test_no_wait_when_the_request_fits_in_the_remaining_tokens(sched, fake_clock):
    sched.update_from_headers(
        "groq", "m", {"x-ratelimit-remaining-tokens": "1000", "x-ratelimit-reset-tokens": "6s"}
    )
    assert sched.acquire("groq", "m", 1000) == 0.0
    assert fake_clock.sleeps == []


def test_no_wait_for_a_bucket_nothing_is_known_about(sched, fake_clock):
    assert sched.acquire("groq", "m", 10**6) == 0.0
    assert fake_clock.sleeps == []


def test_tokens_in_flight_are_reserved_until_the_headers_correct_them(sched):
    sched.update_from_headers(
        "groq", "m", {"x-ratelimit-remaining-tokens": "1000", "x-ratelimit-reset-tokens": "6s"}
    )
    assert sched.acquire("groq", "m", 600) == 0.0
    assert sched.acquire("groq", "m", 600) == pytest.approx(6.0)  # only 400 left in the window


def test_a_reset_that_has_passed_clears_the_bucket(sched, fake_clock):
    sched.update_from_headers(
        "groq", "m", {"x-ratelimit-remaining-tokens": "0", "x-ratelimit-reset-tokens": "6s"}
    )
    fake_clock.advance(10)
    assert sched.acquire("groq", "m", 500) == 0.0


def test_wait_is_what_is_left_of_the_window(sched, fake_clock):
    sched.update_from_headers(
        "groq", "m", {"x-ratelimit-remaining-tokens": "0", "x-ratelimit-reset-tokens": "6s"}
    )
    fake_clock.advance(2.5)
    assert sched.acquire("groq", "m", 500) == pytest.approx(3.5)


def test_empty_request_budget_waits_for_the_request_reset(sched):
    sched.update_from_headers(
        "groq",
        "m",
        {
            "x-ratelimit-remaining-tokens": "9000",
            "x-ratelimit-remaining-requests": "0",
            "x-ratelimit-reset-requests": "45.5s",
        },
    )
    assert sched.acquire("groq", "m", 10) == pytest.approx(45.5)


def test_retry_after_blocks_the_model_for_that_many_seconds(sched):
    sched.update_from_headers("groq", "m", {"retry-after": "7"})
    assert sched.acquire("groq", "m", 10) == pytest.approx(7.0)
    assert sched.acquire("groq", "m", 10) == 0.0  # waited it out


def test_buckets_are_keyed_by_provider_and_model(sched, fake_clock):
    sched.update_from_headers("groq", "big", {"retry-after": "30"})
    assert sched.acquire("groq", "small", 10) == 0.0
    assert sched.acquire("ollama", "big", 10) == 0.0
    assert fake_clock.sleeps == []
    assert sched.acquire("groq", "big", 10) == pytest.approx(30.0)


def test_header_names_are_case_insensitive_and_junk_values_are_ignored(sched):
    sched.update_from_headers(
        "groq", "m", {"X-RateLimit-Remaining-Tokens": "0", "X-RateLimit-Reset-Tokens": "6s"}
    )
    sched.update_from_headers("groq", "m", {"x-ratelimit-reset-tokens": "garbage"})
    sched.update_from_headers("groq", "other", {"x-ratelimit-remaining-tokens": "many"})
    assert sched.acquire("groq", "m", 500) == pytest.approx(6.0)  # junk did not erase the state
    assert sched.acquire("groq", "other", 500) == 0.0


def test_responses_without_rate_limit_headers_change_nothing(sched):
    sched.update_from_headers("ollama", "m", {"content-type": "application/json"})
    assert sched.acquire("ollama", "m", 10**6) == 0.0


def test_a_wait_longer_than_the_cap_is_refused_not_slept(fake_clock):
    s = Scheduler(clock=fake_clock, sleep=fake_clock.sleep, max_wait_s=60)
    s.update_from_headers("groq", "m", {"retry-after": "1200"})  # e.g. the daily quota is spent
    with pytest.raises(RateLimitWindowTooLong) as caught:
        s.acquire("groq", "m", 10)
    assert "groq:m" in str(caught.value)
    assert fake_clock.sleeps == []


def test_a_wait_exactly_at_the_cap_is_slept(fake_clock):
    s = Scheduler(clock=fake_clock, sleep=fake_clock.sleep, max_wait_s=60)
    s.update_from_headers("groq", "m", {"retry-after": "60"})
    assert s.acquire("groq", "m", 10) == pytest.approx(60.0)


# ------------------------------------------------------------------ fallback through the client


def test_fallback_never_uses_training_provider(client_groq_429_forever):
    client_groq_429_forever.complete_json("strong", "translate", VARS, TranslateOut, step="extract")
    providers = {e.provider for e in client_groq_429_forever.runlog.all()}
    assert providers <= {"groq", "ollama"} and "ollama" in providers


def test_offline_uses_ollama_only(client_no_network_except_localhost):
    client_no_network_except_localhost.complete_json(
        "fast", "translate", {"text": "x"}, TranslateOut, step="t"
    )
    assert client_no_network_except_localhost.runlog.last().provider == "ollama"
