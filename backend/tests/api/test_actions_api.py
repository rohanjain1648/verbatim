"""Actions and approval-queue API (Task 19)."""

import pytest
from evidence.stubs import StubClient
from pipeline.stubs import make_interview
from sqlmodel import Session

from verbatim.api.deps import get_llm_client, get_next_steps_graph
from verbatim.api.main import app
from verbatim.llm.schemas import ClassifyQuestionsOut, FollowupEmailOut, NextInterviewOut
from verbatim.models import Action, PiiMap
from verbatim.pipeline.interview_graph import open_checkpointer
from verbatim.pipeline.next_steps_graph import build_next_steps_graph


@pytest.fixture
def pending_email_action(api_engine, project):
    iid = make_interview(api_engine, project, status="done", pseudonym="Baker A")
    with Session(api_engine) as s:
        s.add(PiiMap(interview_id=iid, placeholder="[PERSON_1]", original="Marie"))
        a = Action(
            kind="email_draft",
            payload={"project_id": project, "interview_id": iid, "subject": "Hi [PERSON_1]", "body": "Thanks [PERSON_1]"},
            status="pending",
        )
        s.add(a)
        s.commit()
        return a.id


def test_export_blocked_until_approved(client_api, pending_email_action):
    r = client_api.get(f"/api/actions/{pending_email_action}/export?format=eml")
    assert r.status_code == 409 and r.json()["detail"] == "Approve this action first"


def test_export_after_approval_is_eml_and_mailto_reidentifies_locally(client_api, pending_email_action):
    client_api.post(f"/api/actions/{pending_email_action}/approve")
    r = client_api.get(f"/api/actions/{pending_email_action}/export?format=eml")
    assert r.status_code == 200 and r.headers["content-type"].startswith("message/rfc822")
    assert "Marie" in r.text and "[PERSON_1]" not in r.text
    m = client_api.get(f"/api/actions/{pending_email_action}/export?format=mailto").json()
    assert m["url"].startswith("mailto:") and "Marie" in m["body"]


def test_reject_keeps_export_blocked(client_api, pending_email_action):
    assert client_api.post(f"/api/actions/{pending_email_action}/reject").json()["status"] == "rejected"
    assert client_api.get(f"/api/actions/{pending_email_action}/export?format=eml").status_code == 409


def test_next_steps_requires_a_decision_first_then_creates_pending_actions(
    make_api, api_engine, api_settings, project
):
    saver = open_checkpointer(api_settings.checkpoint_db_path.with_name("next.db"))
    graph = build_next_steps_graph(saver)
    make_interview(api_engine, project, status="done", pseudonym="Baker A")
    llm = StubClient(replies=[
        NextInterviewOut(
            priorities=[{"hypothesis": "H1", "why": "Thin"}],
            who_next=[{"profile": "Baker", "segment": "bakers", "why": "w"}],
            script=[{"question": "How did you handle waste yesterday?", "purpose": "p", "hypothesis": "H1"}],
        ),
        ClassifyQuestionsOut(classifications=[{"idx": 0, "flags": []}]),
        FollowupEmailOut(subject="Thanks", body="Thank you"),
    ])
    api = make_api(llm)
    app.dependency_overrides[get_llm_client] = lambda: llm
    app.dependency_overrides[get_next_steps_graph] = lambda: graph
    try:
        r = api.post(f"/api/projects/{project}/next-steps")
        assert r.status_code == 409 and r.json()["detail"] == "Make a decision first"
        api.post(f"/api/projects/{project}/decisions", json={"choice": "test_more", "rationale": "r"})
        out = api.post(f"/api/projects/{project}/next-steps").json()
        assert out["plan"]["questions"] == ["How did you handle waste yesterday?"]
        assert len(out["actions"]) == 1 and out["actions"][0]["status"] == "pending"
        assert len(api.get(f"/api/projects/{project}/actions").json()) == 1
    finally:
        saver.conn.close()
