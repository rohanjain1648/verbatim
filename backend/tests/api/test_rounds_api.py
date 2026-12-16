"""Verdict rounds API (Task 17): blind call, reveal, Steelman gate, frozen snapshot."""

import pytest
from evidence.stubs import StubClient
from fastapi.testclient import TestClient
from pipeline.stubs import make_interview, make_project
from sqlmodel import Session, select

from verbatim.api.deps import get_llm_client, get_round_graph
from verbatim.api.main import app
from verbatim.config import get_settings
from verbatim.llm.schemas import NarrativeOut, SteelmanOut
from verbatim.models import EvidenceCard, Hypothesis
from verbatim.pipeline.interview_graph import open_checkpointer
from verbatim.pipeline.round_graph import build_round_graph

NOT_ENOUGH = "Not enough evidence"


def _seed(engine):
    """The compliment trap: H2 has six L0/L1 supporting cards from three interviewees."""
    pid = make_project(
        engine,
        hypotheses=(("H1", "Bakers waste bread", "problem"), ("H2", "Bakers pay 30 euros", "wtp")),
    )
    with Session(engine) as s:
        h2 = s.exec(select(Hypothesis).where(Hypothesis.code == "H2")).one()
        h2.prior_confidence = 70
        s.add(h2)
        s.commit()
        h2_id = h2.id
    cards = []
    for n, (rel, level) in enumerate([("friend_family", 0), ("friend_family", 1), ("stranger", 1)]):
        iid = make_interview(engine, pid, status="done", pseudonym=f"P{n}", relationship=rel,
                             segment=f"seg{n}")
        with Session(engine) as s:
            for j in range(2):
                c = EvidenceCard(
                    interview_id=iid, turn_ids=[1], quote=f"I love it {n}{j}", char_span=[0, 3],
                    hypothesis_id=h2_id, stance="supports", level=level, model="m",
                    prompt_version="1",
                )
                s.add(c)
                s.commit()
                cards.append(c.id)
    return pid, h2_id, cards


@pytest.fixture
def seeded(api_engine):
    return _seed(api_engine)


@pytest.fixture
def make_rounds_api(api_engine, api_settings, make_api):
    saver = open_checkpointer(api_settings.checkpoint_db_path.with_name("rounds.db"))
    graph = build_round_graph(saver)

    def make(llm=None) -> TestClient:
        llm = llm or StubClient(replies=[
            NarrativeOut(narrative="Not enough evidence: only compliments [C1].", cited_cards=[1]),
            SteelmanOut(text="The support is only praise [C1].", cited_cards=[1, 999]),
        ])
        client = make_api(llm)
        app.dependency_overrides[get_llm_client] = lambda: llm
        app.dependency_overrides[get_round_graph] = lambda: graph
        app.dependency_overrides[get_settings] = lambda: api_settings
        client.llm_spy = llm  # type: ignore[attr-defined]
        return client

    yield make
    saver.conn.close()


def _new_round(api, hid):
    return api.post(f"/api/hypotheses/{hid}/rounds").json()["round_id"]


def _blind(api, rid, verdict="Supported", confidence=80):
    return api.post(f"/api/rounds/{rid}/blind", json={"verdict": verdict, "confidence": confidence})


def test_agent_view_hidden_until_blind_call(make_rounds_api, seeded):
    api, (_, h2, _) = make_rounds_api(), seeded
    rid = _new_round(api, h2)
    body = api.get(f"/api/rounds/{rid}").json()
    assert body["status"] == "awaiting_blind"
    assert not ({"agent", "narrative", "steelman", "with_edits"} & body.keys())


def test_reveal_after_blind(make_rounds_api, seeded):
    api, (_, h2, _cards) = make_rounds_api(), seeded
    rid = _new_round(api, h2)
    assert _blind(api, rid).status_code == 200
    body = api.get(f"/api/rounds/{rid}").json()
    assert body["status"] == "revealed"
    assert body["agent"]["verdict"] == NOT_ENOUGH and body["disagreement"] is True
    assert body["agent"]["n_strong_pos"] == 0 and body["with_edits"]["verdict"] == NOT_ENOUGH
    assert body["steelman"]["cited_card_ids"] == [1] or body["steelman"]["cited_card_ids"] == []
    assert any(n["kind"] == "friends_supporters" and n["text"] == (
        "2 of the 3 people cheering for H2 are friends or family — worth a second look.")
        for n in body["bias_notes"])


def test_blind_call_cannot_be_repeated(make_rounds_api, seeded):
    api, (_, h2, _) = make_rounds_api(), seeded
    rid = _new_round(api, h2)
    _blind(api, rid)
    assert _blind(api, rid, "Mixed", 10).status_code == 409


def test_supported_requires_steelman_answer(make_rounds_api, seeded):
    api, (_, h2, _) = make_rounds_api(), seeded
    rid = _new_round(api, h2)
    _blind(api, rid)
    r = api.post(f"/api/rounds/{rid}/final", json={"verdict": "Supported", "confidence": 70})
    assert r.status_code == 422
    assert r.json()["detail"] == "Answer the Steelman the No before marking this Supported"
    assert api.get(f"/api/rounds/{rid}").json()["status"] == "revealed"
    ok = api.post(f"/api/rounds/{rid}/final", json={
        "verdict": "Supported", "confidence": 70, "steelman_response": "Two of them pay already."})
    assert ok.status_code == 200 and ok.json()["status"] == "final"
    assert ok.json()["founder_response"] == "Two of them pay already."


def test_non_supported_final_needs_no_answer(make_rounds_api, seeded):
    api, (_, h2, _) = make_rounds_api(), seeded
    rid = _new_round(api, h2)
    _blind(api, rid)
    r = api.post(f"/api/rounds/{rid}/final", json={"verdict": NOT_ENOUGH, "confidence": 40})
    assert r.json()["status"] == "final"


def test_final_before_blind_is_refused(make_rounds_api, seeded):
    api, (_, h2, _) = make_rounds_api(), seeded
    rid = _new_round(api, h2)
    assert api.post(f"/api/rounds/{rid}/final", json={"verdict": "Mixed", "confidence": 1}).status_code == 409


def test_input_validation(make_rounds_api, seeded):
    api, (_, h2, _) = make_rounds_api(), seeded
    rid = _new_round(api, h2)
    assert _blind(api, rid, "Maybe").status_code == 422
    assert _blind(api, rid, "Mixed", 101).status_code == 422


def test_snapshot_frozen_after_reveal(make_rounds_api, seeded):
    api, (_, h2, cards) = make_rounds_api(), seeded
    rid = _new_round(api, h2)
    _blind(api, rid)
    before = api.get(f"/api/rounds/{rid}").json()
    api.post(f"/api/cards/{cards[0]}/review", json={"action": "reject", "reason": "x"})
    after = api.get(f"/api/rounds/{rid}").json()
    assert after["agent"] == before["agent"] and after["with_edits"] == before["with_edits"]
    changes = api.get(f"/api/rounds/{rid}/since").json()
    assert [(c["card_id"], c["action"]) for c in changes] == [(cards[0], "reject")]


def test_new_round_numbers_up_clears_badge_and_reuses_open_round(make_rounds_api, api_engine, seeded):
    api, (_, h2, _) = make_rounds_api(), seeded
    with Session(api_engine) as s:
        h = s.get(Hypothesis, h2)
        h.new_evidence = True
        s.add(h)
        s.commit()
    rid = _new_round(api, h2)
    assert _new_round(api, h2) == rid  # still open: the same round
    with Session(api_engine) as s:
        assert s.get(Hypothesis, h2).new_evidence is False
    _blind(api, rid)
    api.post(f"/api/rounds/{rid}/final", json={"verdict": "Mixed", "confidence": 5})
    second = _new_round(api, h2)
    assert second != rid and api.get(f"/api/rounds/{second}").json()["round_no"] == 2


def test_narrative_never_sees_founder_call(make_rounds_api, seeded):
    api, (_, h2, _) = make_rounds_api(), seeded
    rid = _new_round(api, h2)
    _blind(api, rid, "Supported", 80)
    for call in api.llm_spy.calls:
        text = str(call["variables"])
        assert "Supported" not in text and "80" not in text and "confidence" not in text.lower()
        assert call["prompt_id"] in ("verdict_narrative", "steelman")


def test_invented_number_falls_back_to_template(make_rounds_api, seeded):
    llm = StubClient(replies=[
        NarrativeOut(narrative="Not enough evidence: 5 of 6 bakers pay.", cited_cards=[]),
        NarrativeOut(narrative="Not enough evidence: 5 of 6 bakers pay.", cited_cards=[]),
        SteelmanOut(text="x [C1]", cited_cards=[1]),
    ])
    api, (_, h2, _) = make_rounds_api(llm), seeded
    rid = _new_round(api, h2)
    _blind(api, rid)
    body = api.get(f"/api/rounds/{rid}").json()
    assert "5 of 6" not in body["narrative"] and body["narrative"].startswith(NOT_ENOUGH)
