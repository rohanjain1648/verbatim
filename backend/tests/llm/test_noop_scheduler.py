from verbatim.llm.scheduler import NoopScheduler, estimate_tokens


def test_estimate_tokens_is_ceil_of_a_quarter_of_the_characters():
    assert estimate_tokens("") == 0
    assert estimate_tokens("abcd") == 1
    assert estimate_tokens("abcde") == 2
    assert estimate_tokens("x" * 4001) == 1001


def test_noop_scheduler_never_waits_and_ignores_headers():
    s = NoopScheduler()
    assert s.acquire("groq", "m", 10_000) == 0.0
    assert s.update_from_headers("groq", "m", {"retry-after": "5"}) is None
