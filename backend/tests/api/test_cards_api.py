"""Card review, challenge and translation API (Task 16)."""

import pytest
from evidence.stubs import StubClient
from pipeline.stubs import make_interview, make_project
from sqlmodel import Session, select

from verbatim.llm.schemas import ChallengeOut, TranslateOut
from verbatim.models import Challenge, EvidenceCard, Hypothesis, PiiMap, Turn


def _seed(engine, *, level=4, stance="supports", quote="we bin forty euros of bread a day"):
    pid = make_project(
        engine, hypotheses=(("H1", "Bakers waste bread", "problem"), ("H2", "They pay", "wtp"))
    )
    iid = make_interview(engine, pid, status="done", pseudonym="Baker A", language="fr")
    with Session(engine) as s:
        turns = [
            Turn(interview_id=iid, idx=0, speaker="interviewer", text_pseudo="How much do you waste?", start_s=0.0),
            Turn(interview_id=iid, idx=1, speaker="interviewee", text_pseudo=f"{quote}, [PERSON_1] knows.", start_s=12.5),
        ]
        h1 = s.exec(select(Hypothesis).where(Hypothesis.code == "H1")).one()
        card = EvidenceCard(
            interview_id=iid, turn_ids=[1], quote=quote, char_span=[0, len(quote)],
            hypothesis_id=h1.id, stance=stance, level=level, kinds=["behaviour"],
            confidence=0.9, model="m", prompt_version="1",
        )
        s.add_all([*turns, card, PiiMap(interview_id=iid, placeholder="[PERSON_1]", original="Marie")])
        s.commit()
        return pid, iid, card.id


@pytest.fixture
def seeded(api_engine):
    return _seed(api_engine)


@pytest.fixture
def card(seeded):
    return seeded[2]


def test_reject_requires_reason(client_api, card):
    r = client_api.post(f"/api/cards/{card}/review", json={"action": "reject"})
    assert r.status_code == 422 and r.json()["detail"] == "A reason is required to reject a card"
    r = client_api.post(f"/api/cards/{card}/review", json={"action": "reject", "reason": "  "})
    assert r.status_code == 422


def test_reject_with_reason_and_accept(client_api, card):
    r = client_api.post(f"/api/cards/{card}/review", json={"action": "reject", "reason": "joke"})
    assert r.json()["founder_status"] == "rejected" and r.json()["founder_reason"] == "joke"
    r = client_api.post(f"/api/cards/{card}/review", json={"action": "accept"})
    assert r.json()["founder_status"] == "accepted" and r.json()["founder_reason"] is None


def test_retag_keeps_model_grade(client_api, card):
    client_api.post(f"/api/cards/{card}/review", json={"action": "retag", "level": 2})
    c = client_api.get(f"/api/cards/{card}").json()
    assert (c["level"], c["founder_level"], c["founder_status"]) == (4, 2, "edited")


def test_retag_validates(client_api, card):
    assert client_api.post(f"/api/cards/{card}/review", json={"action": "retag"}).status_code == 422
    assert client_api.post(f"/api/cards/{card}/review", json={"action": "retag", "level": 9}).status_code == 422
    assert client_api.post(f"/api/cards/{card}/review", json={"action": "bogus"}).status_code == 422


def test_no_bulk_accept_route(client_api):
    assert client_api.post("/api/cards/review-bulk", json={}).status_code == 404


def test_board_shows_both_grades_reidentified_quote_and_pseudonym(client_api, seeded):
    pid, _, card = seeded
    client_api.post(f"/api/cards/{card}/review", json={"action": "retag", "level": 2})
    [c] = client_api.get(f"/api/projects/{pid}/board").json()
    assert c["interview_pseudonym"] == "Baker A" and c["start_s"] == 12.5
    assert (c["level"], c["founder_level"]) == (4, 2) and c["hypothesis_code"] == "H1"
    assert c["quote"] == "we bin forty euros of bread a day"


def test_board_filters_and_orders_needs_eye_first(client_api, api_engine, seeded):
    pid, iid, first = seeded
    with Session(api_engine) as s:
        extra = EvidenceCard(
            interview_id=iid, turn_ids=[1], quote="x", char_span=[0, 1], stance="contradicts",
            level=1, needs_eye=True, model="m", prompt_version="1",
        )
        s.add(extra)
        s.commit()
        extra_id = extra.id
    ids = [c["id"] for c in client_api.get(f"/api/projects/{pid}/board").json()]
    assert ids == [extra_id, first]
    assert [c["id"] for c in client_api.get(f"/api/projects/{pid}/board?stance=supports").json()] == [first]
    assert [c["id"] for c in client_api.get(f"/api/projects/{pid}/board?level_min=3").json()] == [first]
    assert client_api.get(f"/api/projects/{pid}/board?interview=999").json() == []
    assert client_api.get("/api/projects/999/board").status_code == 404


def _api_with(make_api, reply):
    return make_api(StubClient(replies=[reply]))


def test_challenge_revised_writes_new_model_grade(make_api, card):
    reply = ChallengeOut.model_validate({
        "outcome": "revised", "explanation": "It is a hypothesis.",
        "revision": {"hypothesis": "H2", "stance": "neutral", "level": 1},
        "citations": [{"turn_id": 1, "quote": "we bin forty euros of bread a day"}],
    })
    api = _api_with(make_api, reply)
    out = api.post(f"/api/cards/{card}/challenge", json={"text": "This is politeness"}).json()
    assert out["outcome"] == "revised" and out["cited_turns"] == [1]
    c = api.get(f"/api/cards/{card}").json()
    assert (c["level"], c["stance"], c["hypothesis_code"], c["model"]) == (1, "neutral", "H2", "challenge:m")


def test_challenge_without_textual_support_is_upheld_via_api(make_api, api_engine, card):
    reply = ChallengeOut.model_validate({
        "outcome": "revised", "revision": {"hypothesis": "H1", "stance": "supports", "level": 0},
        "citations": [{"turn_id": 1, "quote": "nothing like this"}],
    })
    api = _api_with(make_api, reply)
    out = api.post(f"/api/cards/{card}/challenge", json={"text": "politeness"}).json()
    assert out["outcome"] == "upheld"
    assert api.get(f"/api/cards/{card}").json()["level"] == 4
    with Session(api_engine) as s:
        assert [c.outcome for c in s.exec(select(Challenge)).all()] == ["upheld"]


def test_translate_stores_and_labels(make_api, api_engine, card):
    api = _api_with(make_api, TranslateOut(translation="we throw away [PERSON_1] bread"))
    r = api.post(f"/api/cards/{card}/translate").json()
    assert r == {"translation": "we throw away Marie bread", "label": "Machine translation (not evidence)"}
    api.post(f"/api/cards/{card}/translate")  # stored: no second model call
    assert len(api.llm_spy.calls) == 1
