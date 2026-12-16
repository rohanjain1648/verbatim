"""Decisions API (Task 18): rationale required, max 3 tripwires, superseding."""

from sqlmodel import Session, select

from verbatim.models import Hypothesis


def _hid(api_engine):
    with Session(api_engine) as s:
        return s.exec(select(Hypothesis)).first().id


def test_rationale_required(client_api, project):
    r = client_api.post(
        f"/api/projects/{project}/decisions",
        json={"choice": "pivot", "rationale": " ", "tripwires": []},
    )
    assert r.status_code == 422 and r.json()["detail"] == "Write down why"


def test_at_most_three_tripwires(client_api, api_engine, project):
    h1 = _hid(api_engine)
    wires = [{"hypothesis_id": h1, "stance": "contradicts", "min_level": 4, "text": "x"}] * 4
    r = client_api.post(
        f"/api/projects/{project}/decisions",
        json={"choice": "persevere", "rationale": "On track", "tripwires": wires},
    )
    assert r.status_code == 422 and r.json()["detail"] == "At most 3 tripwires"


def test_new_decision_supersedes_previous_and_get_returns_current(client_api, api_engine, project):
    h1 = _hid(api_engine)
    assert client_api.get(f"/api/projects/{project}/decision").json() is None
    first = client_api.post(
        f"/api/projects/{project}/decisions",
        json={
            "choice": "test_more",
            "rationale": "Only three bakers so far",
            "tripwires": [{"hypothesis_id": h1, "stance": "contradicts", "min_level": 3, "text": "no"}],
        },
    ).json()
    assert first["status"] == "open" and first["tripwires"][0]["hypothesis_code"] == "H1"
    second = client_api.post(
        f"/api/projects/{project}/decisions",
        json={"choice": "kill", "rationale": "Enough", "tripwires": []},
    ).json()
    assert client_api.get(f"/api/projects/{project}/decision").json()["id"] == second["id"]
    history = client_api.get(f"/api/projects/{project}/decisions").json()
    assert [(d["choice"], d["status"]) for d in history] == [
        ("test_more", "superseded"),
        ("kill", "open"),
    ]
