"""Coaching inside the per-interview graph (Task 13): the hook gets the run's client and settings."""

import pytest
from pipeline.stubs import PipelineStub, make_project
from sqlmodel import Session, select

from verbatim.config import Settings
from verbatim.llm.client import LlmError, PrivacyViolation, ProvidersExhausted
from verbatim.models import CoachingNote, Interview
from verbatim.pipeline import interview_graph as ig
from verbatim.pipeline.interview_graph import RunContext, build_interview_graph, open_checkpointer
from verbatim.pipeline.runner import retry_interview, start_interview

TRANSCRIPT = """Rohan: Thanks for making time. Would you pay 30 euros a month for a bread app? \
Tell me about your week please, from Monday to Friday, and the weekend as well.
Marie: We throw away about 40 euros of bread a day.
Rohan: Cool. What apps do you use?
Marie: Mostly none.
"""
SOURCE = {"kind": "text", "fmt": "txt", "text": TRANSCRIPT}


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        uploads_dir=tmp_path / "uploads",
        checkpoint_db_path=tmp_path / "checkpoints.db",
    )


@pytest.fixture
def graph(settings):
    saver = open_checkpointer(settings.checkpoint_db_path)
    yield build_interview_graph(saver)
    saver.conn.close()


@pytest.fixture(autouse=True)
def real_hooks_without_the_slow_pseudonymiser(monkeypatch):
    """The real hook list (lock, coaching), and a pseudonymiser that changes nothing."""
    from verbatim.coaching import service as coaching_service  # noqa: F401
    from verbatim.hypotheses import service as hyp_service  # noqa: F401

    monkeypatch.setattr(ig, "pseudonymize", lambda turns, language, terms: (turns, {}))


def run(engine, settings, graph, stub, privacy_mode="standard") -> int:
    project = make_project(engine, privacy_mode=privacy_mode)
    with Session(engine) as session:
        interview = Interview(
            project_id=project, pseudonym="P1", segment="bakers", source_type="txt"
        )
        session.add(interview)
        session.commit()
        interview_id = interview.id or 0
    ctx = RunContext(client=stub, engine=engine, settings=settings, emit=lambda event: None)  # type: ignore[arg-type]
    assert start_interview(graph, ctx, interview_id, SOURCE, []) == "done"
    return interview_id


def stored(engine, interview_id: int) -> dict[str, CoachingNote]:
    with Session(engine) as session:
        query = select(CoachingNote).where(CoachingNote.interview_id == interview_id)
        return {n.kind: n for n in session.exec(query).all()}


def test_a_finished_interview_has_its_coaching_notes(engine, settings, graph):
    stub = PipelineStub()
    interview_id = run(engine, settings, graph, stub)
    notes = stored(engine, interview_id)
    assert sorted(notes) == ["hypothetical", "talk_ratio"]
    assert notes["hypothetical"].quote == "Would you pay 30 euros a month for a bread app?"
    assert notes["hypothetical"].turn_ids == [0]
    # The question the pattern filter missed went to the model; so did the money remark.
    assert [
        c["step"] for c in stub.calls if c["step"] in ("classify_questions", "followup_check")
    ] == [
        "classify_questions",
        "followup_check",
    ]


def test_the_models_calls_use_interview_content_and_the_projects_privacy_mode(
    engine, settings, graph
):
    stub = PipelineStub()
    interview_id = run(engine, settings, graph, stub, privacy_mode="sensitive")
    calls = [c for c in stub.calls if c["step"] in ("classify_questions", "followup_check")]
    assert len(calls) == 2
    assert {c["role"] for c in calls} == {"fast"}
    assert {c["content"] for c in calls} == {"interview"}
    assert {c["privacy_mode"] for c in calls} == {"sensitive"}
    assert {c["interview_id"] for c in calls} == {interview_id}


def test_a_model_outage_in_coaching_does_not_fail_the_interview(engine, settings, graph):
    stub = PipelineStub(errors={"classify_questions": [ProvidersExhausted("classify: exhausted")]})
    interview_id = run(engine, settings, graph, stub)  # still "done"
    assert sorted(stored(engine, interview_id)) == ["hypothetical", "talk_ratio"]


def test_a_failed_model_request_in_coaching_does_not_fail_the_interview(engine, settings, graph):
    error = LlmError("classify_questions: unexpected provider failure (HTTP 400)")
    stub = PipelineStub(errors={"classify_questions": [error], "followup_check": [error]})
    interview_id = run(engine, settings, graph, stub)  # still "done"
    assert sorted(stored(engine, interview_id)) == ["hypothetical", "talk_ratio"]


def test_a_privacy_violation_in_coaching_fails_the_interview_loudly(engine, settings, graph):
    violation = PrivacyViolation("refusing to send 'interview' content to gemini")
    stub = PipelineStub(errors={"classify_questions": [violation]})
    project = make_project(engine)
    with Session(engine) as session:
        interview = Interview(
            project_id=project, pseudonym="P1", segment="bakers", source_type="txt"
        )
        session.add(interview)
        session.commit()
        interview_id = interview.id or 0
    ctx = RunContext(client=stub, engine=engine, settings=settings, emit=lambda event: None)  # type: ignore[arg-type]
    assert start_interview(graph, ctx, interview_id, SOURCE, []) == "failed"
    with Session(engine) as session:
        error = session.get(Interview, interview_id).error  # type: ignore[union-attr]
    assert "run_coaching" in (error or "") and "PrivacyViolation" in (error or "")
    assert stored(engine, interview_id) == {}


def test_a_retry_does_not_duplicate_the_notes(engine, settings, graph, monkeypatch):
    calls: list[str] = []

    def breaks_once(session: Session, interview_id: int) -> None:
        calls.append("hook")
        if len(calls) == 1:
            raise RuntimeError("database is locked")

    monkeypatch.setattr(ig, "POST_PROCESS_HOOKS", [*ig.POST_PROCESS_HOOKS, breaks_once])
    project = make_project(engine)
    with Session(engine) as session:
        interview = Interview(
            project_id=project, pseudonym="P1", segment="bakers", source_type="txt"
        )
        session.add(interview)
        session.commit()
        interview_id = interview.id or 0
    stub = PipelineStub()
    ctx = RunContext(client=stub, engine=engine, settings=settings, emit=lambda event: None)  # type: ignore[arg-type]
    assert start_interview(graph, ctx, interview_id, SOURCE, []) == "failed"
    assert sorted(stored(engine, interview_id)) == ["hypothetical", "talk_ratio"]  # ran first
    assert retry_interview(graph, ctx, interview_id) == "done"
    with Session(engine) as session:
        rows = session.exec(select(CoachingNote).where(CoachingNote.interview_id == interview_id))
        assert sorted(n.kind for n in rows.all()) == ["hypothetical", "talk_ratio"]


def test_a_hook_gets_only_the_resources_it_declares(engine, settings, graph, monkeypatch):
    seen: dict[str, dict] = {}

    def plain(session: Session, interview_id: int) -> None:
        seen["plain"] = {}

    def wants_client(session: Session, interview_id: int, client=None) -> None:
        seen["client"] = {"client": client}

    def wants_both(session: Session, interview_id: int, *, settings=None, client=None) -> None:
        seen["both"] = {"client": client, "settings": settings}

    monkeypatch.setattr(ig, "POST_PROCESS_HOOKS", [plain, wants_client, wants_both])
    stub = PipelineStub()
    run(engine, settings, graph, stub)
    assert seen["plain"] == {}
    assert seen["client"]["client"] is stub
    assert seen["both"] == {"client": stub, "settings": settings}
