"""The per-interview LangGraph (spec 7.1, 7.2): parse to evidence cards, with a speaker check.

Nodes, in order::

    parse -> assign_roles -> pseudonymize -> [label_speakers -> speaker_check] -> save_turns
          -> extract -> second_opinion -> persist -> post_process_hooks

`pseudonymize` runs before the first model call (the speaker labeller): models only ever see
pseudonymised text. `speaker_check` is a graph interrupt; the founder's answer resumes it with
`Command(resume=...)`. Only then are same-speaker runs merged (`merge_same_speaker` renumbers
the turns), the Turn rows saved and cards extracted, so cards cite the final turn idx.

The thread id is `interview-{id}` on a SQLite checkpointer; `pipeline/runner.py` drives it. A
failing node leaves the thread at its last checkpoint and a retry resumes there; every model
call goes through the LLM cache, so a re-run costs no tokens. The state holds plain JSON only;
the runtime dependencies (client, database, settings, any BYO key) travel in the run context,
never in a checkpoint. The checkpoints keep the raw (pre-pseudonymisation) transcript, so the
thread is deleted as soon as its interview is done.
"""

import inspect
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.types import interrupt
from sqlalchemy import Engine
from sqlmodel import Session

from verbatim.config import Settings
from verbatim.domain import Speaker
from verbatim.evidence.extract import extract_cards
from verbatim.evidence.second_opinion import (
    apply_second_opinions,
    run_second_opinion,
    second_opinion_cap,
    select_for_second_opinion,
)
from verbatim.ingest.audio import (
    TranscriptionUnavailable,
    finalize_audio,
    groq_transcription_allowed,
    reencoded_chunks,
    transcribe,
)
from verbatim.ingest.speakers import label_speakers, merge_same_speaker
from verbatim.ingest.transcript_parsers import EmptyTranscriptError, assign_roles, parse_transcript
from verbatim.llm.client import LlmClient, LlmOutputError, LlmUnavailableError
from verbatim.models import Interview, Project
from verbatim.pipeline import service
from verbatim.pipeline.service import card_from_dict, card_to_dict, turn_from_dict, turn_to_dict
from verbatim.privacy.pseudonymize import pseudonymize

# Run in order after `persist`, each in its own committed session. Tasks 12, 13, 14 and 18
# register here (hypothesis lock, coaching, tripwires); `pipeline/hook_registry.py` imports their
# modules in run order, and `api/main.py` imports it. An exception fails the interview with the
# hook's name in `Interview.error`; a retry runs every hook again, so hooks must be idempotent.
# A hook is called `hook(session, interview_id)`. One that also declares a `client` or a
# `settings` parameter is given the run's LLM client or settings by keyword (coaching asks a model).
POST_PROCESS_HOOKS: list[Callable[..., None]] = []
HOOK_RESOURCES = ("client", "settings")


def register_post_process_hook(hook: Callable[..., None], *, first: bool = False) -> None:
    """Add `hook` to the post-process hooks, once: first in the list, or last.

    A module that registers at import is sometimes imported again (a reload), which makes a new
    function object; an entry with the same module and qualified name is therefore replaced
    rather than kept beside the new one.
    """

    def same_hook(other: Callable[..., None]) -> bool:
        return (getattr(other, "__module__", None), getattr(other, "__qualname__", None)) == (
            hook.__module__,
            hook.__qualname__,
        )

    POST_PROCESS_HOOKS[:] = [h for h in POST_PROCESS_HOOKS if not same_hook(h)]
    if first:
        POST_PROCESS_HOOKS.insert(0, hook)
    else:
        POST_PROCESS_HOOKS.append(hook)

SPEAKER_CHECK_TURNS = 10
SECOND_OPINION_FAILURE = {LlmUnavailableError: "unavailable", LlmOutputError: "invalid_output"}


class InterviewState(TypedDict, total=False):
    interview_id: int
    source: dict[str, Any]  # {"kind": "text", "fmt", "text"} or {"kind": "audio", "path"}
    known_terms: list[str]
    turns: list[dict[str, Any]]
    needs_check: bool
    cards: list[dict[str, Any]]
    second_opinions: list[dict[str, Any] | None]  # per card, by position: stored JSON or None


@dataclass
class RunContext:
    """What the nodes need at run time. Never checkpointed (it holds the client and any key)."""

    client: LlmClient
    engine: Engine
    settings: Settings
    emit: Callable[[dict[str, Any]], None]
    byo_groq_key: str | None = None  # for Groq transcription; memory only


@dataclass(frozen=True)
class InterviewInfo:
    project_id: int
    language: str
    privacy_mode: str
    interviewer_name: str | None


class StepFailed(RuntimeError):
    """A node failed. The message (`step: reason`) is what `Interview.error` records."""


class HookFailed(RuntimeError):
    pass


def thread_id(interview_id: int) -> str:
    return f"interview-{interview_id}"


def run_config(interview_id: int) -> dict[str, Any]:
    return {"configurable": {"thread_id": thread_id(interview_id)}}


def interview_info(ctx: RunContext, interview_id: int) -> InterviewInfo:
    with Session(ctx.engine) as session:
        interview = session.get(Interview, interview_id)
        assert interview is not None, f"interview {interview_id} is gone"
        project = session.get(Project, interview.project_id)
        assert project is not None
        return InterviewInfo(
            project_id=project.id or 0,
            language=interview.language,
            privacy_mode=project.privacy_mode,
            interviewer_name=project.interviewer_name or ctx.settings.interviewer_name,
        )


def emit_event(
    ctx: RunContext, interview_id: int, step: str, status: str, detail: Any = None
) -> None:
    event: dict[str, Any] = {"interview_id": interview_id, "step": step, "status": status}
    if detail is not None:
        event["detail"] = detail
    ctx.emit(event)


Node = Callable[[InterviewState, Runtime[RunContext]], dict[str, Any]]


def _step(name: str) -> Callable[[Callable[..., dict[str, Any]]], Node]:
    """Wrap a node: progress events around it, and a failure named after the step.

    The node gets (state, ctx, info) and may return a "_detail" key for its progress event.
    """

    def wrap(fn: Callable[..., dict[str, Any]]) -> Node:
        # No functools.wraps: LangGraph reads the node's own signature to inject `runtime`.
        def node(state: InterviewState, runtime: Runtime[RunContext]) -> dict[str, Any]:
            ctx, interview_id = runtime.context, state["interview_id"]
            emit_event(ctx, interview_id, name, "running")
            try:
                update = fn(state, ctx, interview_info(ctx, interview_id))
            except Exception as exc:
                reason = str(exc)  # LLM errors already start with their step name
                raise StepFailed(
                    reason if reason.startswith(f"{name}:") else f"{name}: {reason}"
                ) from exc
            emit_event(ctx, interview_id, name, "complete", update.pop("_detail", None))
            return update

        node.__name__ = node.__qualname__ = fn.__name__
        return node

    return wrap


def _turns(state: InterviewState) -> list:
    return [turn_from_dict(t) for t in state["turns"]]


# ------------------------------------------------------------------ nodes


def _transcribe_audio(ctx: RunContext, interview_id: int, src: Path, info: InterviewInfo) -> list:
    s = ctx.settings
    has_key = bool(ctx.byo_groq_key) or s.groq_api_key is not None
    allowed = groq_transcription_allowed(s, info.privacy_mode, byo_groq_key=ctx.byo_groq_key)
    kwargs = {"settings": s, "privacy_mode": info.privacy_mode}
    with reencoded_chunks(src) as chunks:
        turns = None
        if has_key and allowed:
            try:
                turns = transcribe(
                    chunks, "groq", info.language, byo_groq_key=ctx.byo_groq_key, **kwargs
                )
            except TranscriptionUnavailable:
                turns = None  # rate limit, outage or bad key: the local engine takes over
        if turns is None:
            turns = transcribe(chunks, "local", info.language, **kwargs)
    service.record_audio_deleted(ctx.engine, interview_id, finalize_audio(src, s.keep_audio))
    return turns


@_step("parse")
def parse(state: InterviewState, ctx: RunContext, info: InterviewInfo) -> dict[str, Any]:
    source = state["source"]
    if source["kind"] == "audio":
        turns = _transcribe_audio(ctx, state["interview_id"], Path(source["path"]), info)
    else:
        turns = parse_transcript(source["text"], source["fmt"])
    if not turns:
        raise EmptyTranscriptError("Transcript is empty")
    return {"turns": [turn_to_dict(t) for t in turns], "_detail": {"turns": len(turns)}}


@_step("assign_roles")
def assign(state: InterviewState, ctx: RunContext, info: InterviewInfo) -> dict[str, Any]:
    turns, needs_check = assign_roles(_turns(state), info.interviewer_name)
    return {"turns": [turn_to_dict(t) for t in turns], "needs_check": needs_check}


@_step("pseudonymize")
def pseudonymise(state: InterviewState, ctx: RunContext, info: InterviewInfo) -> dict[str, Any]:
    language = "fr" if info.language == "fr" else "en"  # the routes accept only these two
    turns = _turns(state)
    # Speaker labels name people too ("Marie: ..."), and those names recur in the text.
    terms = state.get("known_terms", []) + service.speaker_terms([t.raw_speaker for t in turns])
    turns, mapping = pseudonymize(turns, language, terms)
    service.write_pii_map(ctx.engine, state["interview_id"], mapping)
    return {"turns": [turn_to_dict(t) for t in turns], "_detail": {"placeholders": len(mapping)}}


@_step("label_speakers")
def label(state: InterviewState, ctx: RunContext, info: InterviewInfo) -> dict[str, Any]:
    turns = _turns(state)
    unknown = [t for t in turns if t.speaker == Speaker.UNKNOWN]
    # The interviewer's real name stays out of the prompt: the text it would match is
    # pseudonymised anyway, and models only ever see pseudonymised text.
    labelled = label_speakers(
        ctx.client, unknown, interview_id=state["interview_id"], privacy_mode=info.privacy_mode
    )
    by_idx = {t.idx: t for t in labelled}
    return {"turns": [turn_to_dict(by_idx.get(t.idx, t)) for t in turns]}


def speaker_check(state: InterviewState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    """Pause for the founder. Re-runs from the top on resume, so nothing happens before this."""
    answer = interrupt({"kind": "speaker_check"})
    fixed = service.apply_speaker_answer(_turns(state), answer)
    emit_event(runtime.context, state["interview_id"], "speaker_check", "complete")
    return {"turns": [turn_to_dict(t) for t in fixed]}


@_step("save_turns")
def save_turns(state: InterviewState, ctx: RunContext, info: InterviewInfo) -> dict[str, Any]:
    turns = merge_same_speaker(_turns(state))
    service.save_turns(ctx.engine, state["interview_id"], turns)
    return {"turns": [turn_to_dict(t) for t in turns], "_detail": {"turns": len(turns)}}


def _briefs(ctx: RunContext, info: InterviewInfo) -> list:
    with Session(ctx.engine) as session:
        return service.hypothesis_briefs(session, info.project_id)


@_step("extract")
def extract(state: InterviewState, ctx: RunContext, info: InterviewInfo) -> dict[str, Any]:
    turns, t = _turns(state), ctx.settings.t
    result = extract_cards(
        ctx.client,
        turns,
        _briefs(ctx, info),
        state["interview_id"],
        language=info.language,
        window_tokens=t.window_tokens,
        overlap_tokens=t.window_overlap_tokens,
        privacy_mode=info.privacy_mode,
    )
    cards = service.merge_overlapping_cards(result.cards, turns)
    detail = {"cards": len(cards), "rejected": len(result.rejected)}
    return {"cards": [card_to_dict(c) for c in cards], "_detail": detail}


@_step("second_opinion")
def second_opinion(state: InterviewState, ctx: RunContext, info: InterviewInfo) -> dict[str, Any]:
    cards, turns, t = [card_from_dict(c) for c in state["cards"]], _turns(state), ctx.settings.t
    selected = select_for_second_opinion(cards, t)
    briefs = _briefs(ctx, info)
    # Results go by the card's position, never by its span: two cards (different claims, or a
    # merged union span) can share a span, and must not swap grades.
    position = {id(card): i for i, card in enumerate(cards)}
    stored: list[dict[str, Any] | None] = [None] * len(cards)
    graded, failed = list(cards), 0
    for card in selected:  # one call per card, so one failure degrades only its card
        i = position[id(card)]
        try:
            (opinion,) = run_second_opinion(
                ctx.client, [card], turns, briefs,
                interview_id=state["interview_id"], privacy_mode=info.privacy_mode,
            )  # fmt: skip
        except (LlmUnavailableError, LlmOutputError) as exc:
            reason = next(r for kind, r in SECOND_OPINION_FAILURE.items() if isinstance(exc, kind))
            stored[i], graded[i], failed = (
                {"error": reason},
                replace(card, needs_eye=True),
                failed + 1,
            )
            continue
        stored[i] = service.opinion_to_dict(opinion)
        graded[i] = apply_second_opinions([card], [opinion])[0]
    detail = {
        "selected": len(selected),
        "forced_over_cap": max(0, len(selected) - second_opinion_cap(len(cards), t)),
        "failed": failed,
    }
    return {
        "cards": [card_to_dict(c) for c in graded],
        "second_opinions": stored,
        "_detail": detail,
    }


@_step("persist")
def persist(state: InterviewState, ctx: RunContext, info: InterviewInfo) -> dict[str, Any]:
    cards = [card_from_dict(c) for c in state["cards"]]
    service.save_cards(
        ctx.engine, state["interview_id"], info.project_id, cards, state.get("second_opinions", [])
    )
    return {"_detail": {"cards": len(cards)}}


def _hook_resources(hook: Callable[..., None], ctx: RunContext) -> dict[str, Any]:
    """The run's client and settings, for each of them that `hook` declares as a parameter."""
    wanted = inspect.signature(hook).parameters
    available = {"client": ctx.client, "settings": ctx.settings}
    return {name: available[name] for name in HOOK_RESOURCES if name in wanted}


@_step("post_process_hooks")
def post_process(state: InterviewState, ctx: RunContext, info: InterviewInfo) -> dict[str, Any]:
    for hook in POST_PROCESS_HOOKS:
        name = getattr(hook, "__name__", repr(hook))
        try:
            with Session(ctx.engine) as session:
                hook(session, state["interview_id"], **_hook_resources(hook, ctx))
                session.commit()
        except Exception as exc:
            raise HookFailed(f"hook {name} failed: {type(exc).__name__}: {exc}") from exc
    return {"_detail": {"hooks": len(POST_PROCESS_HOOKS)}}


# ------------------------------------------------------------------ the graph


def open_checkpointer(path: Path) -> SqliteSaver:
    """A SqliteSaver on `path` (the saver serialises access with its own lock)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return SqliteSaver(sqlite3.connect(str(path), check_same_thread=False))


def build_interview_graph(checkpointer: SqliteSaver) -> CompiledStateGraph:
    g = StateGraph(InterviewState, context_schema=RunContext)
    nodes = [
        ("parse", parse), ("assign_roles", assign), ("pseudonymize", pseudonymise),
        ("label_speakers", label), ("speaker_check", speaker_check), ("save_turns", save_turns),
        ("extract", extract), ("second_opinion", second_opinion), ("persist", persist),
        ("post_process_hooks", post_process),
    ]  # fmt: skip
    for name, fn in nodes:
        g.add_node(name, fn)
    g.add_edge(START, "parse")
    g.add_edge("parse", "assign_roles")
    g.add_edge("assign_roles", "pseudonymize")
    g.add_conditional_edges(
        "pseudonymize",
        lambda s: "label_speakers" if s.get("needs_check") else "save_turns",
        ["label_speakers", "save_turns"],
    )
    for a, b in [
        ("label_speakers", "speaker_check"), ("speaker_check", "save_turns"),
        ("save_turns", "extract"), ("extract", "second_opinion"), ("second_opinion", "persist"),
        ("persist", "post_process_hooks"), ("post_process_hooks", END),
    ]:  # fmt: skip
        g.add_edge(a, b)
    return g.compile(checkpointer=checkpointer)
