"""The new-evidence badge (Task 14, spec 5.3): a post-process hook that never commits."""

import pytest
from sqlmodel import Session

from verbatim.config import Settings, Thresholds
from verbatim.judgment.verdict import refresh_new_evidence_badges
from verbatim.models import Hypothesis
from verbatim.pipeline import interview_graph
from verbatim.pipeline.interview_graph import RunContext

from .stubs import add_card, add_hypothesis, add_interview, add_project, add_round

SUPPORTED, NOT_ENOUGH, MIXED = "Supported", "Not enough evidence", "Mixed"


def supporters(session, project, hypothesis, n=3, **card_fields):
    """`n` new interviews, each with one strong (L4) card supporting `hypothesis`."""
    made = [add_interview(session, project) for _ in range(n)]
    for interview in made:
        add_card(session, interview, hypothesis, **card_fields)
    return made


def badge(session: Session, hypothesis: Hypothesis) -> bool:
    """The saved badge once the hook runner has committed what the hook left in the session."""
    session.commit()
    session.refresh(hypothesis)
    return hypothesis.new_evidence


@pytest.fixture
def project(session):
    return add_project(session)


@pytest.fixture
def hypothesis(session, project):
    return add_hypothesis(session, project)


@pytest.fixture
def interviews(session, project, hypothesis):
    """Three strong supporters: the verdict today is Supported."""
    return supporters(session, project, hypothesis)


def test_a_verdict_that_moved_since_the_last_round_gets_the_badge(session, hypothesis, interviews):
    add_round(session, hypothesis, NOT_ENOUGH)
    refresh_new_evidence_badges(session, interviews[-1].id)
    assert badge(session, hypothesis) is True


def test_an_unchanged_verdict_gets_no_badge(session, hypothesis, interviews):
    add_round(session, hypothesis, SUPPORTED)
    refresh_new_evidence_badges(session, interviews[-1].id)
    assert badge(session, hypothesis) is False


def test_a_hypothesis_without_a_round_is_left_alone(session, hypothesis, interviews):
    refresh_new_evidence_badges(session, interviews[-1].id)  # nothing to compare with yet
    assert badge(session, hypothesis) is False


def test_a_round_whose_agent_verdict_is_not_frozen_yet_is_left_alone(
    session, hypothesis, interviews
):
    add_round(session, hypothesis, None)
    refresh_new_evidence_badges(session, interviews[-1].id)
    assert badge(session, hypothesis) is False


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [(MIXED, SUPPORTED, False), (SUPPORTED, MIXED, True)],
    ids=["old round differs, latest matches", "latest differs"],
)
def test_only_the_latest_round_is_compared(
    session, hypothesis, interviews, first, second, expected
):
    add_round(session, hypothesis, first, round_no=1)
    add_round(session, hypothesis, second, round_no=2)
    refresh_new_evidence_badges(session, interviews[-1].id)
    assert badge(session, hypothesis) is expected


def test_the_latest_round_is_the_highest_round_number_not_the_last_row(
    session, hypothesis, interviews
):
    add_round(session, hypothesis, SUPPORTED, round_no=2)
    add_round(session, hypothesis, MIXED, round_no=1)  # inserted later, but older
    refresh_new_evidence_badges(session, interviews[-1].id)
    assert badge(session, hypothesis) is False


def test_a_badge_that_is_already_up_stays_up(session, hypothesis, interviews):
    hypothesis.new_evidence = True
    session.add(hypothesis)
    session.commit()
    add_round(session, hypothesis, SUPPORTED)  # the verdict is back to what the round said
    refresh_new_evidence_badges(session, interviews[-1].id)
    assert badge(session, hypothesis) is True  # only a new blind round clears it


def test_the_verdict_comes_from_the_models_grades_not_the_founders_edits(
    session, project, hypothesis
):
    made = supporters(
        session, project, hypothesis,
        founder_status="edited", founder_stance="contradicts", founder_level=0,
    )  # fmt: skip
    add_round(session, hypothesis, SUPPORTED)  # the model's grades still say Supported
    refresh_new_evidence_badges(session, made[-1].id)
    assert badge(session, hypothesis) is False


def test_a_rejected_card_moves_the_verdict(session, project, hypothesis):
    supporters(session, project, hypothesis, n=2)
    third = add_interview(session, project)
    add_card(session, third, hypothesis, founder_status="rejected")  # only two strong are left
    add_round(session, hypothesis, SUPPORTED)
    refresh_new_evidence_badges(session, third.id)
    assert badge(session, hypothesis) is True


def test_the_new_interview_itself_counts_while_it_is_still_processing(session, project, hypothesis):
    supporters(session, project, hypothesis, n=2)
    add_round(session, hypothesis, NOT_ENOUGH)  # two strong supporters: not enough
    new = add_interview(session, project, status="processing")  # the hook runs before "done"
    add_card(session, new, hypothesis)
    refresh_new_evidence_badges(session, new.id)
    assert badge(session, hypothesis) is True  # three strong supporters now


def test_the_hypothesis_own_k_threshold_is_used(session, project):
    k2 = add_hypothesis(session, project, "H1", k_threshold=2)
    k3 = add_hypothesis(session, project, "H2", k_threshold=3)
    for hypothesis in (k2, k3):
        first, second = add_interview(session, project), add_interview(session, project)
        add_card(session, first, hypothesis)
        add_card(session, second, hypothesis)
        add_card(session, second, hypothesis, "contradicts", 3)
        add_round(session, hypothesis, SUPPORTED)
    # Each: two strong supporters (S=8) and one strong contradicter (C=3), three strong in all.
    # With k=2 that is Supported, with k=3 it is Mixed.
    refresh_new_evidence_badges(session, second.id)
    assert (badge(session, k2), badge(session, k3)) == (False, True)


def test_each_hypothesis_of_the_project_is_checked_on_its_own(session, project):
    moved, steady = add_hypothesis(session, project, "H1"), add_hypothesis(session, project, "H2")
    for hypothesis in (moved, steady):
        made = supporters(session, project, hypothesis)
    add_round(session, moved, NOT_ENOUGH)
    add_round(session, steady, SUPPORTED)
    refresh_new_evidence_badges(session, made[-1].id)
    assert (badge(session, moved), badge(session, steady)) == (True, False)


def test_other_projects_are_not_touched(session, hypothesis, interviews):
    other = add_project(session, "other")
    theirs = add_hypothesis(session, other)
    add_card(session, add_interview(session, other), theirs)
    add_round(session, theirs, SUPPORTED)  # would differ from "Not enough evidence" if looked at
    add_round(session, hypothesis, SUPPORTED)
    refresh_new_evidence_badges(session, interviews[0].id)
    assert badge(session, theirs) is False


def test_the_run_settings_thresholds_are_used(session, hypothesis, interviews):
    add_round(session, hypothesis, SUPPORTED)
    strict = Settings(_env_file=None, t=Thresholds(min_strong_interviewees=4))
    refresh_new_evidence_badges(session, interviews[-1].id, settings=strict)
    assert badge(session, hypothesis) is True  # three strong are not enough for this project


def test_the_hook_does_not_commit(session, hypothesis, interviews):
    add_round(session, hypothesis, NOT_ENOUGH)
    refresh_new_evidence_badges(session, interviews[-1].id)
    session.rollback()  # the hook runner commits; without it nothing was saved
    session.refresh(hypothesis)
    assert hypothesis.new_evidence is False


def test_an_unknown_interview_is_a_no_op(session, hypothesis, interviews):
    add_round(session, hypothesis, NOT_ENOUGH)
    refresh_new_evidence_badges(session, 999)
    assert badge(session, hypothesis) is False


def test_a_hook_run_twice_gives_the_same_badge(session, hypothesis, interviews):
    add_round(session, hypothesis, NOT_ENOUGH)
    refresh_new_evidence_badges(session, interviews[-1].id)
    refresh_new_evidence_badges(session, interviews[-1].id)
    assert badge(session, hypothesis) is True


def test_the_hook_is_registered_once():
    assert interview_graph.POST_PROCESS_HOOKS.count(refresh_new_evidence_badges) == 1


def test_the_graph_hands_the_hook_the_run_settings_and_nothing_else():
    settings = Settings(_env_file=None)
    ctx = RunContext(client=object(), engine=None, settings=settings, emit=lambda event: None)
    given = interview_graph._hook_resources(refresh_new_evidence_badges, ctx)
    assert given == {"settings": settings}
