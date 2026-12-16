"""Coaching API (Task 13): the script linter and an interview's coaching notes."""

import pytest
from coaching.stubs import CoachStub
from fastapi.testclient import TestClient
from pipeline.stubs import make_interview, make_project
from sqlmodel import Session, select

from verbatim.llm.client import LlmError, LlmOutputError, ProvidersExhausted
from verbatim.models import CoachingNote, PiiMap

SCRIPT = """1. Tell me about the last time you threw bread away.
2. Would you pay for an app that predicts waste?
Why did you choose that oven?
"""


def lint(client: TestClient, project: int, script: str = SCRIPT):
    return client.post(f"/api/projects/{project}/lint-script", json={"script": script})


# ------------------------------------------------------------------ POST lint-script


def test_lint_script_returns_a_flag_per_question(make_api, project):
    flags = {"Why did you choose that oven?": (["leading"], "What led you to it?")}
    api = make_api(CoachStub(flags=flags))
    r = lint(api, project)
    assert r.status_code == 200
    assert r.json() == {
        "flags": [
            {
                "text": "Tell me about the last time you threw bread away.",
                "kind": "ok",
                "rewrite": None,
            },
            {
                "text": "Would you pay for an app that predicts waste?",
                "kind": "hypothetical",
                "rewrite": None,
            },
            {
                "text": "Why did you choose that oven?",
                "kind": "leading",
                "rewrite": "What led you to it?",
            },
        ]
    }


def test_lint_script_treats_the_script_as_non_personal_text_in_the_projects_privacy_mode(
    make_api, api_engine
):
    sensitive = make_project(api_engine, privacy_mode="sensitive")
    api = make_api(CoachStub())
    assert lint(api, sensitive).status_code == 200
    (call,) = api.llm_spy.calls  # type: ignore[attr-defined]
    assert (call["role"], call["content"], call["privacy_mode"]) == (
        "fast",
        "non_personal",
        "sensitive",
    )
    assert call["interview_id"] is None


def test_lint_script_stores_nothing(make_api, project, api_engine):
    api = make_api(CoachStub())
    lint(api, project)
    with Session(api_engine) as session:
        assert session.exec(select(CoachingNote)).all() == []


def test_lint_script_of_an_unknown_project_is_404(client_api):
    assert lint(client_api, 999).status_code == 404


@pytest.mark.parametrize("script", ["", "   \n  "])
def test_lint_script_needs_a_script(client_api, project, script):
    r = lint(client_api, project, script)
    assert (r.status_code, r.json()["detail"]) == (422, "Script is required")


def test_lint_script_of_prose_has_no_flags_and_no_call(make_api, project):
    api = make_api(CoachStub())
    r = lint(api, project, "Just some notes about the interview.")
    assert r.json() == {"flags": []} and api.llm_spy.calls == []  # type: ignore[attr-defined]


def test_lint_script_refuses_a_script_with_too_many_questions(make_api, project):
    api = make_api(CoachStub())
    r = lint(api, project, "\n".join(f"Question {i}?" for i in range(101)))
    assert (r.status_code, r.json()["detail"]) == (422, "At most 100 questions per script")
    assert api.llm_spy.calls == []  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (ProvidersExhausted("classify_questions: exhausted"), 503),
        (LlmOutputError("classify_questions: bad output"), 502),
        (LlmError("classify_questions: unexpected provider failure"), 502),
    ],
)
def test_lint_script_reports_a_model_failure(make_api, project, error, status):
    api = make_api(CoachStub(errors={"classify_questions": error}))
    r = lint(api, project)
    assert r.status_code == status
    assert "classify_questions" not in r.json()["detail"]


# ------------------------------------------------------------------ GET coaching


def add_notes(engine, interview_id: int) -> None:
    rows = [
        ("talk_ratio", [], "", "You spoke 80% of the words; aim for under 30%."),
        ("missed_followup", [5, 6], "I pay [NAME_1] 40 euros", "Ask [NAME_1] why."),
        ("leading", [8], "Right?", "Ask what happened."),
        ("leading", [2], "Great, no?", "Ask what happened."),
    ]
    with Session(engine) as session:
        session.add(PiiMap(interview_id=interview_id, placeholder="[NAME_1]", original="Marie"))
        for kind, turn_ids, quote, suggestion in rows:
            session.add(
                CoachingNote(
                    interview_id=interview_id,
                    kind=kind,
                    turn_ids=turn_ids,
                    quote=quote,
                    suggestion=suggestion,
                )
            )
        session.commit()


def test_coaching_notes_are_reidentified_and_ordered_by_kind_then_turn(
    client_api, api_engine, project
):
    interview = make_interview(api_engine, project)
    add_notes(api_engine, interview)
    r = client_api.get(f"/api/interviews/{interview}/coaching")
    assert r.status_code == 200
    body = r.json()
    assert [(n["kind"], n["turn_ids"]) for n in body] == [
        ("leading", [2]),
        ("leading", [8]),
        ("missed_followup", [5, 6]),
        ("talk_ratio", []),
    ]
    missed = body[2]
    assert missed["quote"] == "I pay Marie 40 euros" and missed["suggestion"] == "Ask Marie why."
    assert set(missed) == {"id", "kind", "turn_ids", "quote", "suggestion"}


def test_an_interview_without_notes_has_an_empty_list(client_api, api_engine, project):
    interview = make_interview(api_engine, project)
    assert client_api.get(f"/api/interviews/{interview}/coaching").json() == []


def test_coaching_of_an_unknown_interview_is_404(client_api):
    r = client_api.get("/api/interviews/999/coaching")
    assert (r.status_code, r.json()["detail"]) == (404, "Interview not found")
