"""Running the per-interview graph and recording the outcome on the Interview row.

`start_interview`, `resume_interview` (the speaker check) and `retry_interview` (from the last
checkpoint) each drive the graph once and set `Interview.status` to "awaiting_speaker_check",
"done" or "failed" (with the step's reason in `Interview.error`). They are plain blocking calls:
the API runs them as background tasks, tests call them directly.
"""

from typing import Any

from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from verbatim.pipeline import service
from verbatim.pipeline.interview_graph import (
    InterviewState,
    RunContext,
    StepFailed,
    emit_event,
    interview_info,
    run_config,
    thread_id,
)
from verbatim.pipeline.service import turn_from_dict


def _drive(graph: CompiledStateGraph, ctx: RunContext, interview_id: int, payload: Any) -> str:
    """Run (or resume) the graph and record the outcome on the interview. Returns the status."""
    project_id = interview_info(ctx, interview_id).project_id
    service.set_status(ctx.engine, interview_id, "processing")
    emit_event(ctx, interview_id, "pipeline", "processing")
    try:
        graph.invoke(payload, run_config(interview_id), context=ctx)
    except Exception as exc:  # noqa: BLE001 - any failure is recorded; a retry resumes it
        message = str(exc) if isinstance(exc, StepFailed) else f"{type(exc).__name__}: {exc}"
        status, error = "failed", message
    else:
        paused = bool(graph.get_state(run_config(interview_id)).next)
        status, error = ("awaiting_speaker_check" if paused else "done"), None
    finally:
        service.tag_runlog_project(ctx.engine, interview_id, project_id)
    service.set_status(ctx.engine, interview_id, status, error)
    if status == "done":
        graph.checkpointer.delete_thread(thread_id(interview_id))  # type: ignore[union-attr]
    emit_event(ctx, interview_id, "pipeline", status)
    return status


def start_interview(
    graph: CompiledStateGraph,
    ctx: RunContext,
    interview_id: int,
    source: dict[str, Any],
    known_terms: list[str],
) -> str:
    """Run a new interview from the top (a stale thread with the same id is discarded)."""
    graph.checkpointer.delete_thread(thread_id(interview_id))  # type: ignore[union-attr]
    state: InterviewState = {
        "interview_id": interview_id, "source": source, "known_terms": known_terms,
    }  # fmt: skip
    return _drive(graph, ctx, interview_id, state)


def resume_interview(
    graph: CompiledStateGraph, ctx: RunContext, interview_id: int, answer: dict[str, Any]
) -> str:
    """Resume a paused speaker check with the founder's answer."""
    return _drive(graph, ctx, interview_id, Command(resume=answer))


NO_CHECKPOINT = "Nothing to resume — add the interview again."


def retry_interview(graph: CompiledStateGraph, ctx: RunContext, interview_id: int) -> str:
    """Re-run a failed interview from its last checkpoint.

    Without one (the checkpoint database was reset) there is nothing to resume: invoking would
    end at once and pass for done, so the interview stays failed and says why.
    """
    if not graph.get_state(run_config(interview_id)).next:
        service.set_status(ctx.engine, interview_id, "failed", NO_CHECKPOINT)
        emit_event(ctx, interview_id, "pipeline", "failed")
        return "failed"
    return _drive(graph, ctx, interview_id, None)


def paused_turns(graph: CompiledStateGraph, interview_id: int) -> list | None:
    """The guessed turns of an interview paused at the speaker check, else None."""
    snapshot = graph.get_state(run_config(interview_id))
    if "speaker_check" not in snapshot.next:
        return None
    return [turn_from_dict(t) for t in snapshot.values.get("turns", [])]
