from sqlmodel import Session, select

from verbatim.llm.cache import Cache, cache_key
from verbatim.llm.runlog import RunLogger
from verbatim.models import LlmCache, RunLog


def test_cache_key_is_stable_across_variable_order():
    a = cache_key("extract", "1", "m", {"x": 1, "y": [1, 2]})
    b = cache_key("extract", "1", "m", {"y": [1, 2], "x": 1})
    assert a == b and len(a) == 64


def test_cache_key_changes_with_each_component():
    base = cache_key("extract", "1", "m", {"x": 1})
    assert cache_key("other", "1", "m", {"x": 1}) != base
    assert cache_key("extract", "2", "m", {"x": 1}) != base
    assert cache_key("extract", "1", "m2", {"x": 1}) != base
    assert cache_key("extract", "1", "m", {"x": 2}) != base


def test_cache_key_keeps_non_ascii_text_distinct():
    assert cache_key("s", "1", "m", {"t": "café"}) != cache_key("s", "1", "m", {"t": "cafe"})


def test_cache_miss_then_put_then_hit(engine):
    cache = Cache(engine)
    assert cache.get("k") is None
    cache.put("k", {"kind": "text", "data": "bonjour"})
    assert cache.get("k") == {"kind": "text", "data": "bonjour"}


def test_cache_put_overwrites_and_persists_in_table(engine):
    cache = Cache(engine)
    cache.put("k", {"v": 1})
    cache.put("k", {"v": 2})
    assert Cache(engine).get("k") == {"v": 2}
    with Session(engine) as s:
        assert len(s.exec(select(LlmCache)).all()) == 1


def test_runlogger_keeps_memory_and_writes_rows(engine):
    log = RunLogger(engine)
    assert log.last() is None and log.all() == []
    log.log("extract", "groq", "m", "1", 100, 20, 350, False, None, 7)
    log.log("extract", "groq", "m", "1", 0, 0, 0, True, None, 7)
    assert [e.cache_hit for e in log.all()] == [False, True]
    assert log.last().cache_hit is True and log.last().tokens_in == 0
    with Session(engine) as s:
        rows = s.exec(select(RunLog).order_by(RunLog.id)).all()
    assert [(r.step, r.provider, r.tokens_in, r.tokens_out, r.cache_hit, r.interview_id)
            for r in rows] == [
        ("extract", "groq", 100, 20, False, 7),
        ("extract", "groq", 0, 0, True, 7),
    ]
