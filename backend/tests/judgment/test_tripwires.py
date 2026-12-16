"""Tripwires (Task 18): new evidence at or above the tripwire's level reopens the decision."""

from datetime import UTC, datetime, timedelta

from judgment.stubs import add_card, add_hypothesis, add_interview, add_project
from verbatim.judgment.tripwires import check_tripwires, current_decision, make_decision


def _setup(session):
    project = add_project(session)
    h2 = add_hypothesis(session, project, code="H2")
    decision = make_decision(
        session,
        project.id,
        "pivot",
        "H2 has no buyers",
        [{"hypothesis_id": h2.id, "stance": "contradicts", "min_level": 4, "text": "Bakers refuse"}],
    )
    session.commit()
    return project, h2, decision


def test_tripwire_reopens_decision(session):
    project, h2, _ = _setup(session)
    iv = add_interview(session, project)
    card = add_card(session, iv, h2, stance="contradicts", level=4)
    check_tripwires(session, iv.id)
    d = current_decision(session, project.id)
    assert d.status == "reopened"
    assert d.tripwires[0]["status"] == "triggered" and d.tripwires[0]["triggered_by"] == card.id


def test_weaker_evidence_does_not_trip(session):
    project, h2, _ = _setup(session)
    iv = add_interview(session, project)
    add_card(session, iv, h2, stance="contradicts", level=2)
    check_tripwires(session, iv.id)
    assert current_decision(session, project.id).status == "open"


def test_rejected_cards_and_older_interviews_do_not_trip(session):
    project, h2, decision = _setup(session)
    iv = add_interview(session, project, consent_at=decision.at - timedelta(hours=1))
    add_card(session, iv, h2, stance="contradicts", level=5)
    check_tripwires(session, iv.id)
    assert current_decision(session, project.id).status == "open"

    iv2 = add_interview(session, project, consent_at=datetime.now(UTC) + timedelta(minutes=1))
    add_card(session, iv2, h2, stance="contradicts", level=5, founder_status="rejected")
    check_tripwires(session, iv2.id)
    assert current_decision(session, project.id).status == "open"


def test_founder_retag_cannot_disarm_a_tripwire(session):
    project, h2, _ = _setup(session)
    iv = add_interview(session, project)
    add_card(session, iv, h2, stance="contradicts", level=4, founder_level=1, founder_status="edited")
    check_tripwires(session, iv.id)
    assert current_decision(session, project.id).status == "reopened"
