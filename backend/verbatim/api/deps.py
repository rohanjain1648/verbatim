"""FastAPI dependencies that hand routes a ready LLM client.

`get_scheduler` is process-wide: Groq's rate limits belong to the key, not to a request, so
every request shares one `Scheduler`. `get_llm_client` is built per request, because the
database comes from `verbatim.db.engine_for_request` (hosted mode gives each browser session
its own) and because a bring-your-own key can differ from one request to the next.

`get_interview_graph` is the process-wide per-interview graph on the configured checkpoint
database.

All are plain dependency functions: tests replace them with `app.dependency_overrides`.
"""

from threading import Lock
from typing import Annotated

from fastapi import Depends, Header, Request
from langgraph.graph.state import CompiledStateGraph

from verbatim import db
from verbatim.config import get_settings
from verbatim.llm.cache import Cache
from verbatim.llm.client import LlmClient
from verbatim.llm.runlog import RunLogger
from verbatim.llm.scheduler import Scheduler
from verbatim.pipeline.interview_graph import build_interview_graph, open_checkpointer

_scheduler: Scheduler | None = None
_graph: CompiledStateGraph | None = None
_lock = Lock()


def get_scheduler() -> Scheduler:
    """The process-wide rate-limit scheduler, created on first use."""
    global _scheduler
    with _lock:
        if _scheduler is None:
            _scheduler = Scheduler()
        return _scheduler


def get_llm_client(
    request: Request,
    scheduler: Annotated[Scheduler, Depends(get_scheduler)],
    x_groq_key: Annotated[str | None, Header()] = None,
) -> LlmClient:
    """An `LlmClient` for this request: shared scheduler, cache and run log in its database.

    A Groq key in the `X-Groq-Key` header (bring-your-own key) is used for this request only.
    It is kept in the client's memory: never logged, stored or echoed.
    """
    engine = db.engine_for_request(request)
    return LlmClient(
        get_settings(),
        scheduler,
        Cache(engine),
        RunLogger(engine),
        byo_groq_key=(x_groq_key or "").strip() or None,
    )


def get_interview_graph() -> CompiledStateGraph:
    """The per-interview graph on `checkpoint_db_path`, compiled on first use."""
    global _graph
    with _lock:
        if _graph is None:
            _graph = build_interview_graph(open_checkpointer(get_settings().checkpoint_db_path))
        return _graph


_round_graph: CompiledStateGraph | None = None


def get_round_graph() -> CompiledStateGraph:
    """The verdict-round graph on the same checkpoint database, compiled on first use."""
    global _round_graph
    from verbatim.pipeline.round_graph import build_round_graph

    with _lock:
        if _round_graph is None:
            _round_graph = build_round_graph(open_checkpointer(get_settings().checkpoint_db_path))
        return _round_graph


_next_steps_graph: CompiledStateGraph | None = None


def get_next_steps_graph() -> CompiledStateGraph:
    """The next-steps graph on the same checkpoint database, compiled on first use."""
    global _next_steps_graph
    from verbatim.pipeline.next_steps_graph import build_next_steps_graph

    with _lock:
        if _next_steps_graph is None:
            _next_steps_graph = build_next_steps_graph(
                open_checkpointer(get_settings().checkpoint_db_path)
            )
        return _next_steps_graph
