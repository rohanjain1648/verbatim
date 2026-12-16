"""Loading the verdict engine's inputs from the database (Task 14)."""

import pytest

from verbatim.domain import CardStatus, CardView, InterviewMeta, Level, Relationship, Stance
from verbatim.judgment.verdict import load_card_views, load_interview_metas

from .stubs import add_card, add_hypothesis, add_interview, add_project


def test_interview_metas_carry_segment_and_relationship_by_id(session):
    project = add_project(session)
    friend = add_interview(session, project, segment="cafes", relationship="friend_family")
    stranger = add_interview(session, project, segment="bakers")
    assert load_interview_metas(session, project.id) == {
        friend.id: InterviewMeta(friend.id, "cafes", Relationship.FRIEND_FAMILY),
        stranger.id: InterviewMeta(stranger.id, "bakers", Relationship.STRANGER),
    }


def test_only_interviews_that_are_done_or_still_processing_count(session):
    project = add_project(session)
    hypothesis = add_hypothesis(session, project)
    counted = {
        status: add_interview(session, project, status=status) for status in ("done", "processing")
    }
    skipped = {
        status: add_interview(session, project, status=status)
        for status in ("new", "awaiting_speaker_check", "failed")
    }
    for interview in [*counted.values(), *skipped.values()]:
        add_card(session, interview, hypothesis)

    wanted = {i.id for i in counted.values()}
    assert set(load_interview_metas(session, project.id)) == wanted
    assert {c.interview_id for c in load_card_views(session, project.id)} == wanted


def test_other_projects_are_left_out(session):
    mine, other = add_project(session, "mine"), add_project(session, "other")
    h_mine, h_other = add_hypothesis(session, mine), add_hypothesis(session, other)
    interview = add_interview(session, mine)
    add_card(session, interview, h_mine)
    add_card(session, add_interview(session, other), h_other)

    assert set(load_interview_metas(session, mine.id)) == {interview.id}
    assert [c.interview_id for c in load_card_views(session, mine.id)] == [interview.id]


def test_card_views_carry_the_models_grade_and_the_founders_edits(session):
    project = add_project(session)
    h1, h2 = add_hypothesis(session, project), add_hypothesis(session, project, "H2")
    interview = add_interview(session, project)
    plain = add_card(session, interview, h1, "contradicts", 5)
    edited = add_card(
        session, interview, h1, "supports", 3,
        founder_status="edited", founder_hypothesis_id=h2.id,
        founder_stance="neutral", founder_level=0,
    )  # fmt: skip
    unassigned = add_card(session, interview, None, "neutral", 2, founder_status="rejected")

    assert load_card_views(session, project.id) == [
        CardView(
            plain.id, interview.id, h1.id, Stance.CONTRADICTS, Level.L5, CardStatus.PENDING,
            None, None, None,
        ),
        CardView(
            edited.id, interview.id, h1.id, Stance.SUPPORTS, Level.L3, CardStatus.EDITED,
            h2.id, Stance.NEUTRAL, Level.L0,
        ),
        CardView(
            unassigned.id, interview.id, None, Stance.NEUTRAL, Level.L2, CardStatus.REJECTED,
            None, None, None,
        ),
    ]  # fmt: skip


def test_card_views_are_in_id_order(session):
    project = add_project(session)
    hypothesis = add_hypothesis(session, project)
    interviews = [add_interview(session, project) for _ in range(3)]
    ids = [add_card(session, i, hypothesis).id for i in reversed(interviews)]
    assert [c.id for c in load_card_views(session, project.id)] == sorted(ids)


@pytest.mark.parametrize("loader", [load_card_views, load_interview_metas])
def test_an_unknown_project_has_nothing(session, loader):
    assert not loader(session, 999)
