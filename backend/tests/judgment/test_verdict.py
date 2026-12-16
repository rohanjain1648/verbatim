"""The deterministic verdict engine (Task 14): spec 5.3, rules in their exact order."""

from dataclasses import replace

import pytest

from judgment.helpers import H, T, cv, metas
from verbatim.config import Thresholds
from verbatim.domain import CardStatus, Stance, Verdict
from verbatim.judgment.verdict import VerdictFacts, allowed_numbers, compute_verdict

OTHER = H + 1  # another hypothesis


def run(cards, k=3, interviews=None, t=T, **kw) -> VerdictFacts:
    return compute_verdict(cards, metas() if interviews is None else interviews, H, k, t, **kw)


# ----------------------------------------------------------------------------- the four verdicts


def test_compliment_trap_is_not_enough():  # spec 8.1 H2
    cards = [cv(i, "supports", 0) for i in (1, 1, 2, 2, 3)] + [cv(3, "supports", 1)]
    f = compute_verdict(cards, metas(friends={1, 2}), H, k=3, t=T)
    assert f.verdict == Verdict.NOT_ENOUGH and f.S == 0.5 and f.n_strong_pos == 0


def test_supported_needs_k_and_ratio():
    cards = [cv(i, "supports", 4) for i in (1, 2, 3)] + [cv(4, "contradicts", 4)]
    assert compute_verdict(cards, metas(), H, 3, T).verdict == Verdict.SUPPORTED  # S=12 >= 2*4


def test_contradicted():
    cards = [cv(1, "supports", 3)] + [cv(i, "contradicts", 4) for i in (2, 3)]
    assert compute_verdict(cards, metas(), H, 3, T).verdict == Verdict.CONTRADICTED


def test_mixed():
    cards = [cv(i, "supports", 3) for i in (1, 2, 3)] + [cv(i, "contradicts", 4) for i in (4, 5)]
    assert compute_verdict(cards, metas(), H, 3, T).verdict == Verdict.MIXED  # S=9 < 2*8


def test_zero_cards_is_not_enough():
    f = compute_verdict([], metas(), H, 3, T)
    assert f.verdict == Verdict.NOT_ENOUGH
    assert (f.S, f.C, f.n_strong_pos, f.n_strong_neg) == (0.0, 0.0, 0, 0)
    assert f.cited_card_ids == [] and f.n_counted_cards == 0


def test_two_strong_interviewees_are_not_enough_three_are():
    two = [cv(1, "supports", 4), cv(2, "contradicts", 4)]
    assert run(two).verdict == Verdict.NOT_ENOUGH
    assert run([*two, cv(3, "supports", 4)]).verdict != Verdict.NOT_ENOUGH


def test_the_strong_total_adds_the_two_sides_so_an_interviewee_strong_on_both_counts_twice():
    cards = [cv(1, "supports", 4), cv(1, "contradicts", 4), cv(2, "supports", 4)]
    f = run(cards)  # two interviewees, but 2 supporting + 1 contradicting = 3
    assert (f.n_strong_pos, f.n_strong_neg) == (2, 1)
    assert f.verdict != Verdict.NOT_ENOUGH


def test_not_enough_comes_before_every_other_rule():
    # Only 2 strong interviewees: it would be Contradicted (C >= S, n_pos < k), but evidence is thin.
    cards = [cv(1, "contradicts", 5), cv(2, "contradicts", 5)]
    assert run(cards).verdict == Verdict.NOT_ENOUGH


def test_contradicted_when_weight_of_contradiction_reaches_support():
    cards = [cv(i, "supports", 3) for i in (1, 2)] + [cv(i, "contradicts", 3) for i in (3, 4)]
    f = run(cards)  # S == C == 6, n_pos 2 < k
    assert (f.S, f.C) == (6.0, 6.0) and f.verdict == Verdict.CONTRADICTED


def test_contradicted_when_as_many_strong_contradicters_as_supporters_even_if_support_is_heavier():
    cards = [cv(i, "supports", 5) for i in (1, 2)] + [cv(i, "contradicts", 3) for i in (3, 4)]
    f = run(cards)  # S=10 > C=6, but n_neg 2 >= n_pos 2 and n_pos < k
    assert f.S > f.C and f.verdict == Verdict.CONTRADICTED


def test_below_k_without_the_contradicted_conditions_is_mixed():
    cards = [cv(i, "supports", 3) for i in (1, 2)] + [cv(3, "contradicts", 3)]
    f = run(cards)  # n_pos 2 < k 3, C=3 < S=6, n_neg 1 < n_pos 2
    assert f.verdict == Verdict.MIXED


def test_a_contradicted_verdict_needs_fewer_than_k_supporters():
    # n_pos == k: never Contradicted, even when the contradiction outweighs the support.
    cards = [cv(i, "supports", 3) for i in (1, 2, 3)] + [cv(i, "contradicts", 5) for i in (4, 5)]
    f = run(cards)  # S=9 < C=10, n_neg 2 < n_pos 3
    assert f.verdict == Verdict.MIXED


def test_supported_at_exactly_the_ratio():
    cards = [cv(i, "supports", 4) for i in (1, 2, 3)] + [cv(i, "contradicts", 3) for i in (4, 5)]
    f = run(cards)  # S=12 == 2 * C=6
    assert (f.S, f.C) == (12.0, 6.0) and f.verdict == Verdict.SUPPORTED


def test_just_under_the_ratio_is_mixed():
    cards = [cv(i, "supports", 4) for i in (1, 2, 3)] + [cv(i, "contradicts", 3) for i in (4, 5)]
    cards.append(cv(6, "contradicts", 1))  # C=6.5: S=12 < 13
    assert run(cards).verdict == Verdict.MIXED


@pytest.mark.parametrize(
    ("k", "expected"), [(2, Verdict.SUPPORTED), (3, Verdict.MIXED)], ids=["k=2", "k=3"]
)
def test_the_founders_k_decides_how_many_strong_supporters_are_enough(k, expected):
    cards = [cv(1, "supports", 4), cv(2, "supports", 4), cv(3, "contradicts", 3)]
    assert run(cards, k=k).verdict == expected  # S=8 >= 2*3 either way


def test_weights_come_from_the_thresholds():
    t = Thresholds(level_weights={5: 5.0, 4: 40.0, 3: 3.0, 2: 1.0, 1: 0.5, 0: 0.0})
    f = run([cv(1, "supports", 4)], t=t)
    assert f.S == 40.0


def test_the_strong_level_and_minimum_come_from_the_thresholds():
    cards = [cv(i, "supports", 2) for i in (1, 2, 3)]
    assert run(cards).verdict == Verdict.NOT_ENOUGH
    t = Thresholds(strong_level=2)
    assert run(cards, t=t).verdict == Verdict.SUPPORTED
    assert run(cards, t=Thresholds(strong_level=2, min_strong_interviewees=4)).verdict == (
        Verdict.NOT_ENOUGH
    )


# ----------------------------------------------------------------------------- what counts


def test_strong_counts_are_distinct_interviewees_not_cards():
    cards = [cv(1, "supports", 4), cv(1, "supports", 5), cv(1, "supports", 3), cv(2, "supports", 3)]
    f = run(cards)
    assert f.n_strong_pos == 2 and f.S == 15.0  # every card adds weight, an interviewee counts once


def test_a_weak_card_adds_weight_but_not_a_strong_interviewee():
    f = run([cv(1, "supports", 2), cv(1, "supports", 4)])
    assert f.n_strong_pos == 1 and f.S == 5.0
    assert run([cv(2, "supports", 2)]).n_strong_pos == 0


def test_other_hypotheses_and_unassigned_cards_do_not_count():
    cards = [cv(1, "supports", 4), cv(2, "supports", 4, hypothesis_id=OTHER)]
    cards.append(cv(3, "supports", 4, hypothesis_id=None))
    f = run(cards)
    assert f.n_strong_pos == 1 and f.S == 4.0 and f.n_counted_cards == 1


def test_neutral_cards_do_not_count():
    supports = cv(2, "supports", 3)
    f = run([cv(1, "neutral", 5), supports])
    assert (f.S, f.C, f.n_counted_cards, f.cited_card_ids) == (3.0, 0.0, 1, [supports.id])


@pytest.mark.parametrize(
    "status", [CardStatus.PENDING, CardStatus.ACCEPTED, CardStatus.EDITED], ids=lambda s: s.value
)
def test_pending_accepted_and_edited_cards_count(status):
    assert run([cv(1, "supports", 4, status=status)]).S == 4.0


def test_rejections_count_retags_do_not():
    cards = [cv(i, "contradicts", 4) for i in (1, 2, 3)]
    cards[0] = replace(cards[0], status=CardStatus.REJECTED)
    cards[1] = replace(cards[1], founder_stance=Stance.SUPPORTS)
    f = compute_verdict(cards, metas(), H, 3, T)
    assert f.n_strong_neg == 2 and f.excluded_by_founder == {"supports": 0, "contradicts": 1}
    assert compute_verdict(cards, metas(), H, 3, T, use_founder_edits=True).n_strong_neg == 1


def test_a_rejected_card_is_out_in_both_modes():
    card = cv(1, "supports", 4, status=CardStatus.REJECTED, founder_level=5)
    assert run([card]).S == 0.0
    assert run([card], use_founder_edits=True).S == 0.0


def test_founder_retags_are_ignored_unless_asked_for():
    card = cv(1, "supports", 4, founder_stance=Stance.CONTRADICTS, founder_level=0)
    f = run([card])
    assert (f.S, f.C, f.n_strong_pos) == (4.0, 0.0, 1)


def test_founder_stance_and_level_replace_the_models_when_asked_for():
    card = cv(1, "supports", 4, founder_stance=Stance.CONTRADICTS, founder_level=3)
    f = run([card], use_founder_edits=True)
    assert (f.S, f.C, f.n_strong_pos, f.n_strong_neg) == (0.0, 3.0, 0, 1)


def test_a_founder_edit_that_leaves_a_field_unset_keeps_the_models_grade():
    card = cv(1, "supports", 4, founder_level=2)  # stance and hypothesis not edited
    f = run([card], use_founder_edits=True)
    assert (f.S, f.n_strong_pos) == (1.0, 0)


def test_founder_neutral_stance_takes_a_card_out_of_the_with_edits_view():
    card = cv(1, "supports", 4, founder_stance=Stance.NEUTRAL)
    assert run([card]).S == 4.0
    assert run([card], use_founder_edits=True).S == 0.0


def test_a_founder_hypothesis_move_follows_the_card_in_with_edits_view_only():
    leaves = cv(1, "supports", 4, founder_hypothesis_id=OTHER)
    arrives = cv(2, "supports", 4, hypothesis_id=OTHER, founder_hypothesis_id=H)
    cards = [leaves, arrives]
    model, edited = run(cards), run(cards, use_founder_edits=True)
    assert model.cited_card_ids == [leaves.id]
    assert edited.cited_card_ids == [arrives.id]


def test_the_model_view_is_unchanged_by_every_kind_of_founder_edit():
    plain = [cv(i, "supports", 4) for i in (1, 2, 3)]
    edited = [
        replace(
            c,
            founder_stance=Stance.CONTRADICTS,
            founder_level=0,
            founder_hypothesis_id=OTHER,
            status=CardStatus.EDITED,
        )
        for c in plain
    ]
    assert run(edited) == run(plain)


# ----------------------------------------------------------------------------- excluded_by_founder


def test_excluded_by_founder_splits_rejected_cards_by_model_stance():
    cards = [
        cv(1, "supports", 4, status=CardStatus.REJECTED),
        cv(2, "contradicts", 3, status=CardStatus.REJECTED),
        cv(3, "contradicts", 5, status=CardStatus.REJECTED),
        cv(4, "supports", 4),
    ]
    assert run(cards).excluded_by_founder == {"supports": 1, "contradicts": 2}


def test_excluded_by_founder_ignores_neutral_and_other_hypotheses():
    cards = [
        cv(1, "neutral", 4, status=CardStatus.REJECTED),
        cv(2, "supports", 4, status=CardStatus.REJECTED, hypothesis_id=OTHER),
        cv(3, "supports", 4, status=CardStatus.REJECTED, hypothesis_id=None),
    ]
    assert run(cards).excluded_by_founder == {"supports": 0, "contradicts": 0}


def test_excluded_by_founder_is_the_same_in_both_modes():
    # The figure explains the agent verdict, so it reads the model's grade (stance and
    # hypothesis) even when the founder re-tagged the rejected card.
    card = cv(1, "contradicts", 4, status=CardStatus.REJECTED, founder_stance=Stance.SUPPORTS)
    assert run([card]).excluded_by_founder == {"supports": 0, "contradicts": 1}
    assert run([card], use_founder_edits=True).excluded_by_founder == {
        "supports": 0,
        "contradicts": 1,
    }


def test_excluded_by_founder_always_has_both_keys():
    assert run([]).excluded_by_founder == {"supports": 0, "contradicts": 0}


# ----------------------------------------------------------------------------- warnings


def test_warnings():
    cards = [cv(i, "supports", 4) for i in (1, 2, 3)]
    f = compute_verdict(cards, metas(friends={1, 2}, n=3), H, 3, T)
    assert {"friends_strong", "small_n"} <= set(f.warnings)


def test_no_warnings_for_a_clean_project():
    cards = [cv(i, "supports", 4) for i in (1, 2, 3, 4, 5)]
    f = run(cards, interviews=metas(n=5))
    assert f.warnings == []


def test_friends_strong_needs_more_than_half_of_the_strong_supporters():
    cards = [cv(i, "supports", 4) for i in (1, 2, 3, 4)]
    assert "friends_strong" not in run(cards, interviews=metas(friends={1, 2})).warnings  # 2 of 4
    assert "friends_strong" in run(cards, interviews=metas(friends={1, 2, 3})).warnings  # 3 of 4


def test_friends_strong_counts_distinct_strong_supporters_only():
    cards = [
        cv(1, "supports", 4), cv(1, "supports", 5),  # one friend, twice
        cv(2, "supports", 3), cv(3, "supports", 3),
        cv(4, "supports", 2),  # a friend, but not a strong supporter
        cv(5, "contradicts", 4),  # a friend, but a contradicter
    ]  # fmt: skip
    f = run(cards, interviews=metas(friends={1, 4, 5}))
    assert "friends_strong" not in f.warnings  # 1 of 3 strong supporters


def test_friends_strong_is_skipped_without_strong_supporters():
    cards = [cv(i, "supports", 2) for i in (1, 2, 3)]
    assert "friends_strong" not in run(cards, interviews=metas(friends={1, 2, 3})).warnings


def test_segment_concentration_needs_more_than_seventy_percent_of_counted_cards():
    seg = {i: "bakers" if i <= 7 else "cafes" for i in range(1, 11)}
    ten = [cv(i, "supports", 4) for i in range(1, 11)]
    interviews = metas(segments=seg)
    assert "segment_concentration" not in run(ten, interviews=interviews).warnings  # 7 of 10
    eight = [cv(i, "supports", 4) for i in range(1, 9)]
    assert "segment_concentration" in run(eight, interviews=interviews).warnings  # 7 of 8


def test_segment_concentration_counts_cards_not_interviewees():
    cards = [cv(1, "supports", 4), cv(1, "supports", 4), cv(1, "supports", 4), cv(2, "supports", 4)]
    interviews = metas(segments={1: "bakers", 2: "cafes"})
    assert "segment_concentration" in run(cards, interviews=interviews).warnings  # 3 of 4 cards


def test_segment_concentration_ignores_cards_that_do_not_count():
    cards = [cv(1, "supports", 4), cv(2, "supports", 4), cv(3, "supports", 4, hypothesis_id=OTHER)]
    cards += [cv(4, "supports", 4, status=CardStatus.REJECTED)]
    interviews = metas(segments={1: "bakers", 2: "cafes", 3: "bakers", 4: "bakers"})
    assert "segment_concentration" not in run(cards, interviews=interviews).warnings


def test_segment_concentration_is_skipped_without_counted_cards():
    assert run([]).warnings == []  # a project of 10 interviews, no cards


def test_small_n_is_about_the_projects_interviews_not_the_cards():
    cards = [cv(i, "supports", 4) for i in (1, 2, 3)]
    assert "small_n" in run(cards, interviews=metas(n=4)).warnings
    assert "small_n" not in run(cards, interviews=metas(n=5)).warnings
    assert run(cards, interviews=metas(n=4)).n_interviews_total == 4


def test_warnings_come_in_a_fixed_order():
    cards = [cv(i, "supports", 4) for i in (1, 2, 3)]
    interviews = metas(friends={1, 2, 3}, n=3, segments={1: "a", 2: "a", 3: "a"})
    assert run(cards, interviews=interviews).warnings == [
        "friends_strong",
        "segment_concentration",
        "small_n",
    ]


def test_an_interview_missing_from_the_metas_is_not_a_friend():
    cards = [cv(1, "supports", 4), cv(99, "supports", 4), cv(98, "supports", 4)]
    f = run(cards, interviews=metas(friends={1}))  # 98 and 99 are unknown
    assert "friends_strong" not in f.warnings  # 1 of 3 is a friend; the unknown are not


# ----------------------------------------------------------------------------- cited cards


def test_cited_cards_put_contradictions_first_then_level_then_id():
    cards = [
        cv(1, "supports", 5, id=10),
        cv(2, "contradicts", 3, id=11),
        cv(3, "supports", 5, id=5),
        cv(4, "contradicts", 4, id=12),
        cv(5, "contradicts", 4, id=9),
        cv(6, "supports", 4, id=1),
    ]
    assert run(cards).cited_card_ids == [9, 12, 11, 5, 10, 1]


def test_cited_cards_are_capped_at_twelve():
    cards = [cv(i, "supports", 3, id=100 + i) for i in range(1, 21)]
    f = run(cards, interviews=metas(n=20))
    assert f.cited_card_ids == [101 + i for i in range(12)]
    assert f.n_counted_cards == 20  # the cap limits the citations, not the count


def test_contradictions_fill_the_cap_before_any_support():
    contradictions = [cv(i, "contradicts", 3, id=i) for i in range(1, 13)]
    supports = [cv(20, "supports", 5, id=50)]
    f = run(supports + contradictions, interviews=metas(n=20))
    assert f.cited_card_ids == list(range(1, 13))


def test_cited_cards_use_the_effective_grade():
    card = cv(1, "supports", 3, id=7, founder_stance=Stance.CONTRADICTS, founder_level=5)
    other = cv(2, "contradicts", 4, id=8)
    assert run([card, other]).cited_card_ids == [8, 7]  # a support, so after the contradiction
    assert run([card, other], use_founder_edits=True).cited_card_ids == [7, 8]  # L5 beats L4


def test_the_facts_of_a_run_are_the_same_whatever_the_card_order():
    cards = [cv(i, "supports" if i % 2 else "contradicts", 3 + i % 3) for i in range(1, 9)]
    assert run(cards) == run(list(reversed(cards)))


def test_compute_verdict_changes_nothing_it_is_given():
    cards = [cv(i, "supports", 4) for i in (1, 2, 3)]
    interviews = metas(friends={1})
    before = (list(cards), dict(interviews))
    run(cards, interviews=interviews)
    run(cards, interviews=interviews, use_founder_edits=True)
    assert (cards, interviews) == before


# ----------------------------------------------------------------------------- allowed_numbers


def make_facts(**changes) -> VerdictFacts:
    facts = VerdictFacts(
        verdict=Verdict.MIXED,
        S=9.0,
        C=8.5,
        n_strong_pos=3,
        n_strong_neg=2,
        n_interviews_total=7,
        warnings=[],
        cited_card_ids=[4, 5, 6, 7],
        excluded_by_founder={"supports": 1, "contradicts": 2},
        n_counted_cards=11,
    )
    return replace(facts, **changes)


def test_allowed_numbers_lists_every_number_a_narrative_may_state():
    allowed = allowed_numbers(make_facts(), k=3)
    assert allowed == {"9", "8.5", "3", "2", "7", "4", "11", "1"}


def test_allowed_numbers_formats_whole_weights_as_ints_and_others_with_one_decimal():
    allowed = allowed_numbers(make_facts(S=0.5, C=12.0), k=5)
    assert {"0.5", "12", "5"} <= allowed
    assert "12.0" not in allowed and "0.50" not in allowed


def test_allowed_numbers_includes_k_and_the_excluded_counts():
    facts = make_facts(
        n_strong_pos=0,
        n_strong_neg=0,
        n_interviews_total=0,
        cited_card_ids=[],
        n_counted_cards=0,
        S=0.0,
        C=0.0,
        excluded_by_founder={"supports": 6, "contradicts": 4},
    )
    assert allowed_numbers(facts, k=9) == {"0", "9", "6", "4", "10"}  # 10 = all excluded


def test_allowed_numbers_of_a_real_run():
    cards = [cv(i, "supports", 4) for i in (1, 2, 3)] + [cv(4, "contradicts", 4)]
    cards.append(cv(5, "contradicts", 3, status=CardStatus.REJECTED))
    facts = run(cards, interviews=metas(n=6))
    assert allowed_numbers(facts, k=3) == {"12", "4", "3", "1", "6", "0"}
    # 12 = S, 4 = C and cited, 3 = n_strong_pos and k, 1 = n_strong_neg and the rejected, 6 = n,
    # 0 = rejected supporters


def test_allowed_numbers_does_not_let_a_card_id_pass_as_a_count():
    facts = make_facts(cited_card_ids=[40, 41])
    assert "40" not in allowed_numbers(facts, k=3)
