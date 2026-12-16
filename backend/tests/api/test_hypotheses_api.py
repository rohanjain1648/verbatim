"""Projects and hypotheses API (Task 12): pre-registration, locking, versioned edits, lint."""

import importlib
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pipeline.stubs import make_interview
from pydantic import BaseModel
from sqlmodel import Session, select

from verbatim.hypotheses import service as hyp_service
from verbatim.llm.client import LlmOutputError, ProvidersExhausted
from verbatim.llm.prompts import load_prompt
from verbatim.models import Hypothesis, Interview
from verbatim.pipeline import interview_graph as ig

from .conftest import upload, wait_status

PROJECT = {
    "name": "Fournil",
    "idea": "Bread subscriptions",
    "segments": ["bakers", "cafes"],
    "interviewer_name": "Rohan",
    "privacy_mode": "standard",
}
HYPOTHESIS = {
    "statement": "Bakers lose sales when the corner shop is closed",
    "type": "problem",
    "k_threshold": 3,
    "falsify_text": "Fewer than 3 of 5 bakers lost a sale last month",
    "prior_confidence": 73,
}
TYPE_ERROR = "Type must be one of: problem, customer, solution, wtp"


def add_h(client: TestClient, project_id: int, **overrides: Any):
    return client.post(f"/api/projects/{project_id}/hypotheses", json={**HYPOTHESIS, **overrides})


def get_h(client: TestClient, hypothesis_id: int) -> dict[str, Any]:
    r = client.get(f"/api/hypotheses/{hypothesis_id}")
    assert r.status_code == 200
    return r.json()


@pytest.fixture
def new_project(client_api) -> int:
    """A project made through the API, with no hypotheses yet."""
    r = client_api.post("/api/projects", json=PROJECT)
    assert r.status_code == 200
    return r.json()["id"]


@pytest.fixture
def project_with_h1(client_api, new_project) -> int:
    assert add_h(client_api, new_project).status_code == 200
    return new_project


@pytest.fixture
def h1(client_api, project_with_h1) -> int:
    """The id of the project's first hypothesis."""
    return client_api.get(f"/api/projects/{project_with_h1}/hypotheses").json()[0]["id"]


@pytest.fixture
def lock(api_engine) -> Callable[[int], None]:
    """Lock a project's hypotheses the way the first finished interview does."""

    def lock_project(project_id: int) -> None:
        interview_id = make_interview(api_engine, project_id)
        with Session(api_engine) as session:
            hyp_service.lock_project_hypotheses(session, interview_id)
            session.commit()

    return lock_project


# ------------------------------------------------------------------ the brief's tests


def test_edit_after_lock_is_versioned(client_api, project_with_h1, h1, lock):
    lock(project_with_h1)
    client_api.patch(f"/api/hypotheses/{h1}", json={"k_threshold": 2})
    h = client_api.get(f"/api/hypotheses/{h1}").json()
    assert h["version"] == 2 and h["history"][0]["k_threshold"] == 3


def test_edit_before_lock_not_versioned(client_api, project_with_h1, h1):
    client_api.patch(f"/api/hypotheses/{h1}", json={"k_threshold": 2})
    assert client_api.get(f"/api/hypotheses/{h1}").json()["version"] == 1


def test_max_seven(client_api, new_project):
    for _ in range(7):
        assert add_h(client_api, new_project).status_code == 200
    r = add_h(client_api, new_project)
    assert r.status_code == 422 and r.json()["detail"] == "At most 7 hypotheses"


# ------------------------------------------------------------------ projects


def test_create_and_list_projects(client_api):
    assert client_api.get("/api/projects").json() == []
    r = client_api.post("/api/projects", json=PROJECT)
    assert r.status_code == 200
    created = r.json()
    assert created["id"] and created["created_at"]
    assert {k: created[k] for k in PROJECT} == PROJECT
    second = client_api.post("/api/projects", json={"name": "Other"}).json()
    assert [p["id"] for p in client_api.get("/api/projects").json()] == [
        created["id"],
        second["id"],
    ]


def test_project_defaults_and_cleanup(client_api):
    r = client_api.post(
        "/api/projects",
        json={"name": "  Fournil  ", "segments": [" bakers ", "", "  ", "cafes"],
              "interviewer_name": "   "},
    )  # fmt: skip
    body = r.json()
    assert body["name"] == "Fournil" and body["segments"] == ["bakers", "cafes"]
    assert body["idea"] == "" and body["privacy_mode"] == "standard"
    assert body["interviewer_name"] is None


@pytest.mark.parametrize(
    ("overrides", "detail"),
    [
        ({"name": ""}, "Name is required"),
        ({"name": "   "}, "Name is required"),
        ({"privacy_mode": "paranoid"}, "Privacy mode must be standard or sensitive"),
    ],
)
def test_project_validation(client_api, overrides, detail):
    r = client_api.post("/api/projects", json={**PROJECT, **overrides})
    assert r.status_code == 422 and r.json()["detail"] == detail
    assert client_api.get("/api/projects").json() == []


def test_sensitive_projects_are_allowed(client_api):
    r = client_api.post("/api/projects", json={**PROJECT, "privacy_mode": "sensitive"})
    assert r.status_code == 200 and r.json()["privacy_mode"] == "sensitive"


# ------------------------------------------------------------------ creating hypotheses


def test_codes_are_assigned_in_creation_order(client_api, new_project):
    made = [add_h(client_api, new_project, statement=f"Claim {n}").json() for n in range(3)]
    assert [h["code"] for h in made] == ["H1", "H2", "H3"]
    listed = client_api.get(f"/api/projects/{new_project}/hypotheses").json()
    assert [h["code"] for h in listed] == ["H1", "H2", "H3"]
    assert [h["statement"] for h in listed] == ["Claim 0", "Claim 1", "Claim 2"]


def test_a_new_hypothesis_is_unlocked_and_at_version_one(client_api, new_project):
    h = add_h(client_api, new_project).json()
    assert h["project_id"] == new_project and h["version"] == 1 and h["history"] == []
    assert h["locked_at"] is None and h["new_evidence"] is False
    assert {k: h[k] for k in HYPOTHESIS} == HYPOTHESIS


def test_defaults_and_trimming(client_api, new_project):
    h = client_api.post(
        f"/api/projects/{new_project}/hypotheses",
        json={"statement": "  Bakers waste flour  ", "type": "problem"},
    ).json()
    assert h["statement"] == "Bakers waste flour"
    assert (h["k_threshold"], h["falsify_text"], h["prior_confidence"]) == (3, "", 50)


def test_each_project_numbers_its_own_hypotheses(client_api, new_project):
    other = client_api.post("/api/projects", json={"name": "Other"}).json()["id"]
    add_h(client_api, new_project)
    assert add_h(client_api, other).json()["code"] == "H1"


def test_the_cap_is_per_project(client_api, new_project):
    other = client_api.post("/api/projects", json={"name": "Other"}).json()["id"]
    for _ in range(7):
        add_h(client_api, new_project)
    assert add_h(client_api, other).status_code == 200
    assert len(client_api.get(f"/api/projects/{new_project}/hypotheses").json()) == 7


@pytest.mark.parametrize(
    ("overrides", "detail"),
    [
        ({"statement": ""}, "Statement is required"),
        ({"statement": " \n "}, "Statement is required"),
        ({"type": "feature"}, TYPE_ERROR),
        ({"type": ""}, TYPE_ERROR),
        ({"k_threshold": 0}, "k_threshold must be between 1 and 10"),
        ({"k_threshold": 11}, "k_threshold must be between 1 and 10"),
        ({"prior_confidence": -1}, "prior_confidence must be between 0 and 100"),
        ({"prior_confidence": 101}, "prior_confidence must be between 0 and 100"),
    ],
)
def test_creation_validation(client_api, new_project, overrides, detail):
    r = add_h(client_api, new_project, **overrides)
    assert r.status_code == 422 and r.json()["detail"] == detail
    assert client_api.get(f"/api/projects/{new_project}/hypotheses").json() == []


@pytest.mark.parametrize("k", [1, 10])
@pytest.mark.parametrize("prior", [0, 100])
@pytest.mark.parametrize("type_", ["problem", "customer", "solution", "wtp"])
def test_the_edges_of_the_valid_ranges(client_api, new_project, k, prior, type_):
    r = add_h(client_api, new_project, k_threshold=k, prior_confidence=prior, type=type_)
    assert r.status_code == 200


def test_an_invalid_hypothesis_does_not_use_up_a_code(client_api, new_project):
    add_h(client_api, new_project, k_threshold=0)
    assert add_h(client_api, new_project).json()["code"] == "H1"


def test_unknown_project_is_404(client_api):
    assert add_h(client_api, 999).status_code == 404
    assert client_api.get("/api/projects/999/hypotheses").status_code == 404
    assert add_h(client_api, 999).json()["detail"] == "Project not found"


def test_unknown_hypothesis_is_404(client_api):
    assert client_api.get("/api/hypotheses/999").json()["detail"] == "Hypothesis not found"
    assert client_api.patch("/api/hypotheses/999", json={"k_threshold": 2}).status_code == 404
    assert client_api.post("/api/hypotheses/999/lint").status_code == 404


# ------------------------------------------------------------------ editing


def test_edit_before_lock_overwrites_in_place(client_api, h1):
    r = client_api.patch(
        f"/api/hypotheses/{h1}",
        json={"statement": "  Bakers lose weekend sales ", "type": "customer", "k_threshold": 5,
              "falsify_text": "Fewer than 5", "prior_confidence": 20},
    )  # fmt: skip
    assert r.status_code == 200
    h = get_h(client_api, h1)
    assert r.json() == h
    assert (h["statement"], h["type"], h["k_threshold"]) == (
        "Bakers lose weekend sales",
        "customer",
        5,
    )
    assert (h["falsify_text"], h["prior_confidence"]) == ("Fewer than 5", 20)
    assert h["version"] == 1 and h["history"] == [] and h["locked_at"] is None


def test_a_partial_patch_leaves_other_fields_alone(client_api, h1):
    client_api.patch(f"/api/hypotheses/{h1}", json={"k_threshold": 4})
    h = get_h(client_api, h1)
    assert h["k_threshold"] == 4
    assert {k: h[k] for k in HYPOTHESIS if k != "k_threshold"} == {
        k: v for k, v in HYPOTHESIS.items() if k != "k_threshold"
    }


def test_a_patch_cannot_unlock_or_rewrite_the_bookkeeping(client_api, project_with_h1, h1, lock):
    lock(project_with_h1)
    before = get_h(client_api, h1)
    r = client_api.patch(
        f"/api/hypotheses/{h1}",
        json={"locked_at": None, "version": 1, "history": [], "code": "H9", "project_id": 99},
    )
    assert r.status_code == 200 and get_h(client_api, h1) == before


def test_the_history_keeps_the_previous_values(client_api, project_with_h1, h1, lock):
    lock(project_with_h1)
    before = get_h(client_api, h1)
    client_api.patch(
        f"/api/hypotheses/{h1}",
        json={"statement": "Bakers lose sales on Sundays", "k_threshold": 2,
              "falsify_text": "Fewer than 2", "type": "customer"},
    )  # fmt: skip
    h = get_h(client_api, h1)
    assert (h["version"], len(h["history"])) == (2, 1)
    entry = h["history"][0]
    assert set(entry) == {
        "version", "statement", "k_threshold", "falsify_text", "type", "prior_confidence", "at",
    }  # fmt: skip
    assert {k: entry[k] for k in entry if k != "at"} == {
        "version": 1, "statement": before["statement"], "k_threshold": 3,
        "falsify_text": before["falsify_text"], "type": "problem", "prior_confidence": 73,
    }  # fmt: skip
    assert (
        entry["at"] and h["statement"] == "Bakers lose sales on Sundays" and h["k_threshold"] == 2
    )
    assert h["locked_at"] == before["locked_at"]  # an edit does not unlock or relock


def test_each_edit_after_lock_adds_a_version(client_api, project_with_h1, h1, lock):
    lock(project_with_h1)
    for k in (2, 4, 6):
        client_api.patch(f"/api/hypotheses/{h1}", json={"k_threshold": k})
    h = get_h(client_api, h1)
    assert h["version"] == 4 and h["k_threshold"] == 6
    assert [(e["version"], e["k_threshold"]) for e in h["history"]] == [(1, 3), (2, 2), (3, 4)]


def test_an_edit_that_changes_nothing_is_not_a_version(client_api, project_with_h1, h1, lock):
    lock(project_with_h1)
    same = {"k_threshold": 3, "statement": f"  {HYPOTHESIS['statement']}  "}
    assert client_api.patch(f"/api/hypotheses/{h1}", json=same).status_code == 200
    assert client_api.patch(f"/api/hypotheses/{h1}", json={}).status_code == 200
    h = get_h(client_api, h1)
    assert h["version"] == 1 and h["history"] == []


def test_a_prior_confidence_edit_after_lock_is_a_version_with_the_old_value_recorded(
    client_api, project_with_h1, h1, lock
):
    lock(project_with_h1)
    client_api.patch(f"/api/hypotheses/{h1}", json={"prior_confidence": 10})
    client_api.patch(f"/api/hypotheses/{h1}", json={"prior_confidence": 90})
    h = get_h(client_api, h1)
    assert h["version"] == 3 and h["prior_confidence"] == 90
    assert [(e["version"], e["prior_confidence"]) for e in h["history"]] == [(1, 73), (2, 10)]


def test_a_prior_confidence_edit_before_lock_is_free(client_api, project_with_h1, h1):
    client_api.patch(f"/api/hypotheses/{h1}", json={"prior_confidence": 10})
    h = get_h(client_api, h1)
    assert h["version"] == 1 and h["history"] == [] and h["prior_confidence"] == 10


@pytest.mark.parametrize(
    ("body", "detail"),
    [
        ({"statement": "  "}, "Statement is required"),
        ({"type": "feature"}, TYPE_ERROR),
        ({"k_threshold": 0}, "k_threshold must be between 1 and 10"),
        ({"k_threshold": 11}, "k_threshold must be between 1 and 10"),
        ({"prior_confidence": 101}, "prior_confidence must be between 0 and 100"),
    ],
)
@pytest.mark.parametrize("locked", [False, True])
def test_a_rejected_edit_changes_nothing(
    client_api, project_with_h1, h1, lock, body, detail, locked
):
    if locked:
        lock(project_with_h1)
    before = get_h(client_api, h1)
    r = client_api.patch(f"/api/hypotheses/{h1}", json={"falsify_text": "changed", **body})
    assert r.status_code == 422 and r.json()["detail"] == detail
    assert get_h(client_api, h1) == before


# ------------------------------------------------------------------ locking


def test_lock_sets_locked_at_on_every_unlocked_hypothesis_of_the_project(
    client_api, new_project, lock
):
    ids = [add_h(client_api, new_project, statement=f"Claim {n}").json()["id"] for n in range(3)]
    other = client_api.post("/api/projects", json={"name": "Other"}).json()["id"]
    other_id = add_h(client_api, other).json()["id"]
    lock(new_project)
    assert all(get_h(client_api, i)["locked_at"] for i in ids)
    assert get_h(client_api, other_id)["locked_at"] is None


def test_locking_again_keeps_the_first_lock_time(client_api, project_with_h1, h1, lock):
    lock(project_with_h1)
    first = get_h(client_api, h1)["locked_at"]
    lock(project_with_h1)
    assert get_h(client_api, h1)["locked_at"] == first


def test_lock_with_no_hypotheses_or_no_interview_is_a_no_op(api_engine, new_project):
    interview_id = make_interview(api_engine, new_project)
    with Session(api_engine) as session:
        hyp_service.lock_project_hypotheses(session, interview_id)  # no hypotheses
        hyp_service.lock_project_hypotheses(session, 9999)  # no such interview
        session.commit()


def test_the_lock_hook_is_the_first_post_process_hook():
    assert ig.POST_PROCESS_HOOKS[0] is hyp_service.lock_project_hypotheses
    assert [h.__name__ for h in ig.POST_PROCESS_HOOKS].count("lock_project_hypotheses") == 1


def test_importing_the_module_again_does_not_register_the_hook_twice(monkeypatch):
    def other_hook(session: Session, interview_id: int) -> None:
        pass

    hooks = [other_hook, *ig.POST_PROCESS_HOOKS]  # another task's hook is already registered
    monkeypatch.setattr(ig, "POST_PROCESS_HOOKS", hooks)
    importlib.reload(hyp_service)
    assert [h.__name__ for h in hooks].count("lock_project_hypotheses") == 1
    assert hooks[:2] == [hyp_service.lock_project_hypotheses, other_hook]  # first, others after
    monkeypatch.undo()
    importlib.reload(hyp_service)  # leave the real hook list in step with the reloaded module
    assert ig.POST_PROCESS_HOOKS[0] is hyp_service.lock_project_hypotheses
    assert [h.__name__ for h in ig.POST_PROCESS_HOOKS].count("lock_project_hypotheses") == 1


def test_hypotheses_lock_when_the_first_interview_is_done(client_api, project):
    listing = f"/api/projects/{project}/hypotheses"
    assert [h["locked_at"] for h in client_api.get(listing).json()] == [None]
    r = upload(client_api, project, "zoom.vtt", consent=True)
    wait_status(client_api, r.json()["id"], "done")
    assert all(h["locked_at"] for h in client_api.get(listing).json())


def test_an_interview_that_fails_before_the_end_does_not_lock(client_api_llm_breaks_once, project):
    api = client_api_llm_breaks_once
    listing = f"/api/projects/{project}/hypotheses"
    r = upload(api, project, "zoom.vtt", consent=True)
    wait_status(api, r.json()["id"], "failed")
    assert [h["locked_at"] for h in api.get(listing).json()] == [None]
    api.post(f"/api/interviews/{r.json()['id']}/retry")
    wait_status(api, r.json()["id"], "done")
    assert all(h["locked_at"] for h in api.get(listing).json())


# ------------------------------------------------------------------ added after the lock


def test_a_hypothesis_added_after_the_lock_is_created_locked(client_api, project_with_h1, lock):
    lock(project_with_h1)
    listing = f"/api/projects/{project_with_h1}/hypotheses"
    first_lock = client_api.get(listing).json()[0]["locked_at"]
    late = add_h(client_api, project_with_h1, statement="A late idea").json()
    assert late["code"] == "H2" and late["locked_at"] is not None and late["version"] == 1
    assert [e["event"] for e in late["history"]] == ["added_after_lock"]
    assert late["history"][0]["at"] and set(late["history"][0]) == {"event", "at"}
    assert get_h(client_api, late["id"]) == late
    first = client_api.get(listing).json()[0]
    assert first["locked_at"] == first_lock and first["history"] == []  # H1 is untouched


def test_a_hypothesis_added_before_the_lock_is_unlocked_and_has_no_history(client_api, new_project):
    for n in range(3):
        h = add_h(client_api, new_project, statement=f"Claim {n}").json()
        assert h["locked_at"] is None and h["history"] == []


def test_a_late_hypothesis_stays_in_its_own_project(client_api, project_with_h1, lock):
    lock(project_with_h1)
    other = client_api.post("/api/projects", json={"name": "Other"}).json()["id"]
    h = add_h(client_api, other).json()
    assert h["locked_at"] is None and h["history"] == []


def test_a_late_hypothesis_edit_is_versioned_like_any_locked_one(client_api, project_with_h1, lock):
    lock(project_with_h1)
    late = add_h(client_api, project_with_h1, statement="A late idea").json()
    client_api.patch(f"/api/hypotheses/{late['id']}", json={"k_threshold": 2})
    h = get_h(client_api, late["id"])
    assert h["version"] == 2 and [e.get("event") for e in h["history"]] == [
        "added_after_lock",
        None,
    ]
    assert h["history"][1]["version"] == 1 and h["history"][1]["k_threshold"] == 3


def test_a_hypothesis_added_after_the_lock_still_counts_toward_the_cap(
    client_api, project_with_h1, lock
):
    lock(project_with_h1)
    for _ in range(6):
        assert add_h(client_api, project_with_h1).status_code == 200
    r = add_h(client_api, project_with_h1)
    assert r.status_code == 422 and r.json()["detail"] == "At most 7 hypotheses"


# ------------------------------------------------------------------ goalpost moves


def test_goalpost_moves_lists_only_hypotheses_edited_after_lock(
    client_api, api_engine, new_project, lock
):
    ids = [add_h(client_api, new_project, statement=f"Claim {n}").json()["id"] for n in range(3)]
    client_api.patch(f"/api/hypotheses/{ids[0]}", json={"k_threshold": 9})  # before lock: free
    lock(new_project)
    client_api.patch(f"/api/hypotheses/{ids[1]}", json={"k_threshold": 2})
    client_api.patch(f"/api/hypotheses/{ids[1]}", json={"falsify_text": "moved"})
    client_api.patch(f"/api/hypotheses/{ids[2]}", json={"k_threshold": 3})  # no change
    with Session(api_engine) as session:
        assert hyp_service.goalpost_moves(session, new_project) == [
            {"code": "H2", "versions_after_lock": 2}
        ]


def test_goalpost_moves_lists_hypotheses_added_after_the_lock(
    client_api, api_engine, project_with_h1, lock
):
    lock(project_with_h1)
    add_h(client_api, project_with_h1, statement="Late one")  # H2, never edited
    late = add_h(client_api, project_with_h1, statement="Late two").json()  # H3, then edited
    client_api.patch(f"/api/hypotheses/{late['id']}", json={"k_threshold": 2})
    h1_id = client_api.get(f"/api/projects/{project_with_h1}/hypotheses").json()[0]["id"]
    client_api.patch(f"/api/hypotheses/{h1_id}", json={"k_threshold": 9})  # a plain edit
    with Session(api_engine) as session:
        assert hyp_service.goalpost_moves(session, project_with_h1) == [
            {"code": "H1", "versions_after_lock": 1},
            {"code": "H2", "versions_after_lock": 0, "added_after_lock": True},
            {"code": "H3", "versions_after_lock": 1, "added_after_lock": True},
        ]


def test_goalpost_moves_is_empty_without_edits(client_api, api_engine, project_with_h1, lock):
    lock(project_with_h1)
    with Session(api_engine) as session:
        assert hyp_service.goalpost_moves(session, project_with_h1) == []
        assert hyp_service.goalpost_moves(session, 9999) == []


def test_goalpost_moves_stays_inside_its_project(client_api, api_engine, project_with_h1, lock):
    other = client_api.post("/api/projects", json={"name": "Other"}).json()["id"]
    other_id = add_h(client_api, other).json()["id"]
    lock(other)
    client_api.patch(f"/api/hypotheses/{other_id}", json={"k_threshold": 2})
    with Session(api_engine) as session:
        assert hyp_service.goalpost_moves(session, project_with_h1) == []
        assert hyp_service.goalpost_moves(session, other) == [
            {"code": "H1", "versions_after_lock": 1}
        ]


# ------------------------------------------------------------------ lint


class LintStub:
    """Stands in for LlmClient: records the call, renders the real prompt, answers canned JSON."""

    def __init__(self, reply: dict[str, Any] | None = None, error: Exception | None = None):
        self.reply = reply if reply is not None else {"suggestions": []}
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def complete_json(
        self,
        role: str,
        prompt_id: str,
        variables: dict[str, Any],
        schema: type[BaseModel],
        content: str = "interview",
        *,
        step: str,
        interview_id: int | None = None,
        privacy_mode: str | None = None,
    ) -> BaseModel:
        rendered = load_prompt(prompt_id).render(variables)  # the variables must fit the template
        self.calls.append(
            {"role": role, "prompt_id": prompt_id, "variables": variables, "content": content,
             "step": step, "interview_id": interview_id, "privacy_mode": privacy_mode,
             "rendered": rendered}
        )  # fmt: skip
        if self.error is not None:
            raise self.error
        return schema.model_validate(self.reply)


LINT_REPLY = {
    "suggestions": [
        {"kind": "two_claims", "text": "This mixes a problem and a price. Try: Bakers lose sales."},
        {"kind": "not_falsifiable", "text": "Nothing could disprove this."},
        {"kind": "vague_segment", "text": "Say which bakers."},
        {"kind": "solution_in_problem", "text": "It assumes an app."},
    ]
}


@pytest.fixture
def lint_api(make_api) -> TestClient:
    return make_api(LintStub(LINT_REPLY))


@pytest.fixture
def lint_project(lint_api) -> tuple[int, int]:
    """(project id, hypothesis id) on a client whose LLM is the lint stub."""
    pid = lint_api.post("/api/projects", json=PROJECT).json()["id"]
    return pid, add_h(lint_api, pid).json()["id"]


def test_lint_returns_the_four_kinds_as_the_model_gave_them(lint_api, lint_project):
    _, hid = lint_project
    r = lint_api.post(f"/api/hypotheses/{hid}/lint")
    assert r.status_code == 200
    assert r.json() == LINT_REPLY


def test_a_clean_hypothesis_gets_no_suggestions(make_api):
    api = make_api(LintStub({"suggestions": []}))
    hid = add_h(api, api.post("/api/projects", json=PROJECT).json()["id"]).json()["id"]
    assert api.post(f"/api/hypotheses/{hid}/lint").json() == {"suggestions": []}


def test_lint_drops_any_other_kind_and_empty_text(make_api):
    api = make_api(LintStub({"suggestions": [
        {"kind": "vague_terms", "text": "An old kind."},
        {"kind": "threshold_unclear", "text": "Another old kind."},
        {"kind": "made_up", "text": "Not a kind."},
        {"kind": "two_claims", "text": "   "},
        {"kind": "vague_segment", "text": "  Say which bakers.  "},
    ]}))  # fmt: skip
    hid = add_h(api, api.post("/api/projects", json=PROJECT).json()["id"]).json()["id"]
    assert api.post(f"/api/hypotheses/{hid}/lint").json() == {
        "suggestions": [{"kind": "vague_segment", "text": "Say which bakers."}]
    }


def test_the_lint_prompt_lints_one_hypothesis_and_defines_the_four_kinds():
    prompt = load_prompt("hypothesis_lint")
    assert prompt.placeholders == {"hypothesis"}
    for kind in ("not_falsifiable", "two_claims", "vague_segment", "solution_in_problem"):
        assert f'"{kind}"' in prompt.system
    assert '"suggestions"' in prompt.system and '"kind"' in prompt.system
    assert '"text"' in prompt.system


def test_lint_asks_the_fast_model_with_non_personal_content(lint_api, lint_project):
    _, hid = lint_project
    lint_api.post(f"/api/hypotheses/{hid}/lint")
    (call,) = lint_api.llm_spy.calls  # type: ignore[attr-defined]
    assert call["role"] == "fast" and call["content"] == "non_personal"
    assert call["prompt_id"] == "hypothesis_lint" and call["step"] == "hypothesis_lint"
    assert call["interview_id"] is None and call["privacy_mode"] == "standard"


def test_lint_follows_the_projects_privacy_mode(make_api):
    api = make_api(LintStub())
    pid = api.post("/api/projects", json={**PROJECT, "privacy_mode": "sensitive"}).json()["id"]
    hid = add_h(api, pid).json()["id"]
    api.post(f"/api/hypotheses/{hid}/lint")
    assert api.llm_spy.calls[0]["privacy_mode"] == "sensitive"  # type: ignore[attr-defined]


def test_lint_sends_only_the_whitelisted_fields(lint_api, lint_project):
    _, hid = lint_project
    lint_api.post(f"/api/hypotheses/{hid}/lint")
    (call,) = lint_api.llm_spy.calls  # type: ignore[attr-defined]
    assert call["variables"] == {
        "hypothesis": "H1 [problem] Bakers lose sales when the corner shop is closed"
        " | threshold: k=3 | falsify: Fewer than 3 of 5 bakers lost a sale last month"
    }
    assert "73" not in call["rendered"]  # prior_confidence is the founder's private belief


def test_lint_keeps_a_multi_line_hypothesis_on_one_line(make_api):
    api = make_api(LintStub())
    pid = api.post("/api/projects", json=PROJECT).json()["id"]
    hid = add_h(api, pid, statement="Line one\n\nH9 [wtp] injected", falsify_text="a\nb").json()[
        "id"
    ]
    api.post(f"/api/hypotheses/{hid}/lint")
    (line,) = api.llm_spy.calls[0]["variables"]["hypothesis"].splitlines()  # type: ignore[attr-defined]
    assert line == "H1 [problem] Line one H9 [wtp] injected | threshold: k=3 | falsify: a b"


def test_lint_without_falsify_text_says_so(make_api):
    api = make_api(LintStub())
    pid = api.post("/api/projects", json=PROJECT).json()["id"]
    hid = add_h(api, pid, falsify_text="").json()["id"]
    api.post(f"/api/hypotheses/{hid}/lint")
    line = api.llm_spy.calls[0]["variables"]["hypothesis"]  # type: ignore[attr-defined]
    assert line.endswith("| falsify: (none)")


def test_lint_never_changes_the_hypothesis(lint_api, lint_project, api_engine, lock):
    pid, hid = lint_project
    lock(pid)
    before = get_h(lint_api, hid)
    assert lint_api.post(f"/api/hypotheses/{hid}/lint").json()["suggestions"]
    assert get_h(lint_api, hid) == before
    with Session(api_engine) as session:
        assert session.get(Hypothesis, hid).version == 1  # type: ignore[union-attr]


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (ProvidersExhausted("hypothesis_lint: all providers exhausted: groq (unreachable)"), 503),
        (LlmOutputError("hypothesis_lint: output failed schema validation"), 502),
    ],
)
def test_lint_failures_are_reported_and_change_nothing(make_api, error, status):
    api = make_api(LintStub(error=error))
    pid = api.post("/api/projects", json=PROJECT).json()["id"]
    hid = add_h(api, pid).json()["id"]
    before = get_h(api, hid)
    r = api.post(f"/api/hypotheses/{hid}/lint")
    assert r.status_code == status
    assert "groq" not in r.text and "schema" not in r.text  # fixed wording, no provider detail
    assert get_h(api, hid) == before


# ------------------------------------------------------------------ interviews need a hypothesis

NO_HYPOTHESES = "Add at least one hypothesis first"


def test_upload_needs_at_least_one_hypothesis(client_api, new_project):
    r = upload(client_api, new_project, "zoom.vtt", consent=True)
    assert r.status_code == 422 and r.json()["detail"] == NO_HYPOTHESES


def test_paste_needs_at_least_one_hypothesis(client_api, new_project):
    payload = {"text": "Rohan: Hi?\nMarie: Hello.\n", "pseudonym": "P1", "segment": "bakers",
               "consent": True}  # fmt: skip
    r = client_api.post(f"/api/projects/{new_project}/interviews/paste", json=payload)
    assert r.status_code == 422 and r.json()["detail"] == NO_HYPOTHESES


def test_a_project_without_hypotheses_creates_no_interview_row(client_api, api_engine, new_project):
    upload(client_api, new_project, "zoom.vtt", consent=True)
    with Session(api_engine) as session:
        assert session.exec(select(Interview)).all() == []


def test_adding_the_first_hypothesis_lets_interviews_in(client_api, new_project):
    assert upload(client_api, new_project, "zoom.vtt", consent=True).status_code == 422
    assert add_h(client_api, new_project).status_code == 200
    r = upload(client_api, new_project, "zoom.vtt", consent=True)
    assert r.status_code == 200
    wait_status(client_api, r.json()["id"], "done")


def test_the_hypothesis_check_is_per_project(client_api, project, new_project):
    assert upload(client_api, new_project, "zoom.vtt", consent=True).status_code == 422
    assert upload(client_api, project, "zoom.vtt", consent=True).status_code == 200


def test_an_unknown_project_is_still_404_for_interviews(client_api):
    assert upload(client_api, 999, "zoom.vtt", consent=True).status_code == 404
