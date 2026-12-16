"""The bias mirror (Task 15, spec 5.4): factual notes on the founder's own review behaviour."""

from judgment.helpers import H, T, cv, metas
from verbatim.config import Thresholds
from verbatim.domain import CardStatus, RoundView, Stance, Verdict
from verbatim.judgment.bias_mirror import BiasNote, compute_bias_mirror

TAIL = "— worth a second look."
OTHER = H + 1  # another hypothesis


def reviewed(sup_acc=0, sup_rej=0, con_acc=0, con_rej=0, sup_edit=0, con_edit=0, **fields):
    """Reviewed cards on `H`: supporting and contradicting, by what the founder did with them.

    Interviews cycle through 1..10 (`metas()`), each a segment of its own, so no segment piles up.
    """
    plan = [
        ("supports", CardStatus.ACCEPTED, sup_acc),
        ("supports", CardStatus.REJECTED, sup_rej),
        ("supports", CardStatus.EDITED, sup_edit),
        ("contradicts", CardStatus.ACCEPTED, con_acc),
        ("contradicts", CardStatus.REJECTED, con_rej),
        ("contradicts", CardStatus.EDITED, con_edit),
    ]
    cards = []
    for stance, status, how_many in plan:
        for _ in range(how_many):
            cards.append(cv(len(cards) % 10 + 1, stance, 3, status=status, **fields))
    return cards


def round_view(
    code="H3", agent="Contradicted", with_edits=None, final=None, confidence=None, hypothesis_id=3
):
    """A round of `code`; the verdict with edits is the agent's unless given."""
    return RoundView(
        hypothesis_id=hypothesis_id,
        hypothesis_code=code,
        agent_verdict=Verdict(agent),
        with_edits_verdict=Verdict(with_edits or agent),
        founder_final_verdict=None if final is None else Verdict(final),
        final_confidence=confidence,
    )


def run(cards=(), interviews=None, rounds=(), goalposts=(), prior=None, t=T, **kw):
    interviews = metas() if interviews is None else interviews
    return compute_bias_mirror(list(cards), interviews, list(rounds), list(goalposts), prior or {}, t, **kw)


def of_kind(notes, kind):
    return [n for n in notes if n.kind == kind]


# ----------------------------------------------------------------------------- the brief's cases


def test_friends_supporters_fires_on_compliment_trap():
    cards = [cv(1, "supports", 0), cv(2, "supports", 1), cv(3, "supports", 0)]
    notes = compute_bias_mirror(cards, metas(friends={1, 2}), [], [], {}, T, code_by_id={H: "H2"})
    assert notes[0].text == (
        "2 of the 3 people cheering for H2 are friends or family — worth a second look."
    )


def test_asymmetric_acceptance_needs_five_each():
    cards = reviewed(sup_acc=4, sup_rej=0, con_acc=0, con_rej=4)
    assert not of_kind(compute_bias_mirror(cards, metas(), [], [], {}, T), "asymmetric_acceptance")


def test_bias_mirror_empty_project():
    assert compute_bias_mirror([], {}, [], [], {}, T) == []


def test_edits_moved_verdict():
    rounds = [round_view("H3", agent="Contradicted", with_edits="Mixed")]
    notes = compute_bias_mirror([], {}, rounds, [], {}, T)
    assert notes[0].text == "Your edits moved H3 from Contradicted to Mixed — worth a second look."


# ----------------------------------------------------------------------------- asymmetric acceptance


def test_asymmetric_acceptance_fires_with_the_exact_text():
    cards = reviewed(sup_acc=9, sup_rej=1, con_acc=2, con_rej=4)
    [note] = of_kind(run(cards), "asymmetric_acceptance")
    assert note.text == (
        "You kept 9 of 10 cards that support H1 and 2 of 6 that contradict it — worth a second look."
    )
    assert note.hypothesis_code == "H1"
    assert note.evidence == {
        "supports_kept": 9,
        "supports_reviewed": 10,
        "contradicts_kept": 2,
        "contradicts_reviewed": 6,
    }


def test_edited_cards_count_as_kept():
    cards = reviewed(sup_acc=4, sup_edit=4, sup_rej=2, con_edit=1, con_rej=5)
    [note] = of_kind(run(cards), "asymmetric_acceptance")
    assert "You kept 8 of 10 cards that support H1 and 1 of 6 that contradict it" in note.text


def test_pending_cards_are_not_reviewed():
    cards = reviewed(sup_acc=6, con_rej=5) + [cv(1, "contradicts", 3) for _ in range(5)]
    [note] = of_kind(run(cards), "asymmetric_acceptance")
    assert "6 of 6 cards that support H1 and 0 of 5 that contradict it" in note.text


def test_asymmetric_gap_must_be_more_than_thirty_points():
    # 8/10 against 5/10 is a gap of exactly 0.30 (0.8 - 0.5 is 0.30000000000000004 in floats).
    cards = reviewed(sup_acc=8, sup_rej=2, con_acc=5, con_rej=5)
    assert not of_kind(run(cards), "asymmetric_acceptance")
    cards = reviewed(sup_acc=8, sup_rej=2, con_acc=4, con_rej=6)
    assert of_kind(run(cards), "asymmetric_acceptance")


def test_asymmetric_acceptance_is_quiet_when_contradicting_cards_are_kept_more():
    cards = reviewed(sup_acc=1, sup_rej=9, con_acc=9, con_rej=1)
    assert not of_kind(run(cards), "asymmetric_acceptance")


def test_asymmetric_acceptance_reads_the_models_grade_per_hypothesis():
    other = reviewed(sup_acc=9, sup_rej=1, con_acc=2, con_rej=4, hypothesis_id=OTHER)
    neutral = [cv(1, "neutral", 3, status=CardStatus.REJECTED) for _ in range(9)]
    founder_retagged = reviewed(
        sup_acc=5, con_rej=5, founder_stance=Stance.CONTRADICTS, founder_hypothesis_id=OTHER
    )
    notes = of_kind(run(other + neutral + founder_retagged), "asymmetric_acceptance")
    assert [n.hypothesis_code for n in notes] == ["H1", "H2"]  # the model's hypothesis: H1 and H2
    assert "5 of 5 cards that support H1 and 0 of 5 that contradict it" in notes[0].text
    assert "9 of 10 cards that support H2" in notes[1].text


def test_asymmetric_thresholds_come_from_config():
    cards = reviewed(sup_acc=4, con_rej=4)
    assert of_kind(run(cards, t=Thresholds(asym_min_each=4)), "asymmetric_acceptance")
    cards = reviewed(sup_acc=5, sup_rej=5, con_acc=4, con_rej=6)
    assert not of_kind(run(cards), "asymmetric_acceptance")
    assert of_kind(run(cards, t=Thresholds(asym_gap=0.05)), "asymmetric_acceptance")


# ----------------------------------------------------------------------------- friends and family


def test_friends_supporters_counts_each_person_once_at_any_level():
    cards = [
        cv(1, "supports", 5),
        cv(1, "supports", 0),  # the same friend again
        cv(2, "supports", 0),
        cv(3, "supports", 2),
        cv(3, "supports", 1),
    ]
    [note] = of_kind(run(cards, metas(friends={1, 2})), "friends_supporters")
    assert note.text.startswith("2 of the 3 people cheering for H1 are friends or family")
    assert note.evidence == {"friends": 2, "supporters": 3}


def test_friends_supporters_ignores_rejected_and_non_supporting_cards_and_other_hypotheses():
    cards = [
        cv(1, "supports", 4),
        cv(2, "supports", 4, status=CardStatus.REJECTED),  # a friend, but the founder took it out
        cv(3, "contradicts", 4),
        cv(4, "neutral", 0),
        cv(5, "supports", 4, hypothesis_id=OTHER),
    ]
    notes = of_kind(run(cards, metas(friends={2, 3, 4, 5})), "friends_supporters")
    assert [n.hypothesis_code for n in notes] == ["H2"]  # only the other hypothesis's friend


def test_friends_supporters_must_be_over_half():
    cards = [cv(1, "supports", 4), cv(2, "supports", 4)]
    assert not of_kind(run(cards, metas(friends={1})), "friends_supporters")  # exactly 0.5
    assert of_kind(run(cards, metas(friends={1}), t=Thresholds(friends_supporters=0.4)), "friends_supporters")


def test_an_interviewee_missing_from_the_interviews_is_a_supporter_not_a_friend():
    cards = [cv(1, "supports", 4), cv(99, "supports", 4)]
    assert not of_kind(run(cards, metas(friends={1})), "friends_supporters")  # 1 of 2


# ----------------------------------------------------------------------------- segment concentration


def test_segment_concentration_fires_with_a_floored_percentage():
    interviews = metas(n=11, segments={i: "bakeries" for i in range(1, 9)})
    cards = [cv(i, "supports", 3) for i in range(1, 12)]  # 8 of 11 cards: 72.7%
    [note] = of_kind(run(cards, interviews), "segment_concentration")
    assert note.text == (
        "72% of your evidence comes from one segment (bakeries) — worth a second look."
    )
    assert note.hypothesis_code is None
    assert note.evidence == {"segment": "bakeries", "cards": 8, "total": 11}


def test_segment_concentration_counts_every_non_rejected_card_and_no_rejected_one():
    interviews = metas(segments={i: "bakeries" for i in range(1, 8)})  # 7 of 10 interviews
    cards = [cv(i, "supports", 3) for i in range(1, 11)]
    assert not of_kind(run(cards, interviews), "segment_concentration")  # exactly 0.7
    cards[8:] = [cv(i, "supports", 3, status=CardStatus.REJECTED) for i in (9, 10)]
    cards.append(cv(5, "neutral", 0, hypothesis_id=None))  # a neutral, unassigned card counts too
    [note] = of_kind(run(cards, interviews), "segment_concentration")  # 8 of 9
    assert note.text.startswith("88% of your evidence comes from one segment (bakeries)")


def test_segment_concentration_threshold_comes_from_config():
    interviews = metas(segments={i: "bakeries" for i in range(1, 6)})
    cards = [cv(i, "supports", 3) for i in range(1, 11)]  # 0.5
    assert not of_kind(run(cards, interviews), "segment_concentration")
    assert of_kind(run(cards, interviews, t=Thresholds(segment_warning=0.4)), "segment_concentration")


def test_cards_of_unknown_interviews_never_make_a_segment():
    cards = [cv(99, "supports", 3)]
    assert not of_kind(run(cards), "segment_concentration")


# ----------------------------------------------------------------------------- goalpost moves


def test_goalpost_moved_texts_and_pluralisation():
    goalposts = [
        {"code": "H1", "versions_after_lock": 1},
        {"code": "H2", "versions_after_lock": 2},
    ]
    one, two = of_kind(run(goalposts=goalposts), "goalpost_moved")
    assert one.text == "You changed H1 after it was locked (1 edit) — worth a second look."
    assert two.text == "You changed H2 after it was locked (2 edits) — worth a second look."
    assert (one.hypothesis_code, one.evidence) == ("H1", {"versions_after_lock": 1})


def test_goalpost_added_after_the_first_interview():
    goalposts = [{"code": "H4", "versions_after_lock": 0, "added_after_lock": True}]
    [note] = of_kind(run(goalposts=goalposts), "goalpost_moved")
    assert note.text == "You added H4 after the first interview was analysed — worth a second look."
    assert note.hypothesis_code == "H4"


def test_goalpost_added_and_then_edited_gives_both_facts():
    goalposts = [{"code": "H4", "versions_after_lock": 2, "added_after_lock": True}]
    added, changed = of_kind(run(goalposts=goalposts), "goalpost_moved")
    assert "You added H4" in added.text
    assert "You changed H4 after it was locked (2 edits)" in changed.text


def test_goalposts_that_did_not_move_say_nothing():
    goalposts = [
        {"code": "H1", "versions_after_lock": 0},
        {"code": "H2"},
        {"code": "H3", "versions_after_lock": 0, "added_after_lock": False},
    ]
    assert run(goalposts=goalposts) == []


# ----------------------------------------------------------------------------- belief stickiness


def test_belief_stickiness_fires_when_confidence_holds_against_the_evidence():
    rounds = [round_view("H3", "Contradicted", final="Contradicted", confidence=70)]
    [note] = of_kind(run(rounds=rounds, prior={3: 70}), "belief_stickiness")
    assert note.text == (
        "Your confidence in H3 stayed at 70% or rose, though the evidence says Contradicted"
        " — worth a second look."
    )
    assert note.hypothesis_code == "H3"
    assert note.evidence == {
        "prior_confidence": 70,
        "final_confidence": 70,
        "agent_verdict": "Contradicted",
    }


def test_belief_stickiness_names_the_prior_when_confidence_rose():
    rounds = [round_view("H3", "Not enough evidence", final="Mixed", confidence=90)]
    [note] = of_kind(run(rounds=rounds, prior={3: 60}), "belief_stickiness")
    assert "stayed at 60% or rose, though the evidence says Not enough evidence" in note.text
    assert note.evidence["final_confidence"] == 90


def test_belief_stickiness_needs_every_condition():
    def notes(agent="Contradicted", final="Contradicted", confidence=70, prior=None):
        rounds = [round_view("H3", agent, final=final, confidence=confidence)]
        return of_kind(run(rounds=rounds, prior={3: 70} if prior is None else prior), "belief_stickiness")

    assert notes()
    assert not notes(confidence=69)  # confidence fell
    assert not notes(agent="Supported", final="Supported")  # the evidence agrees
    assert not notes(agent="Mixed", final="Mixed")
    assert not notes(final=None)  # no final call yet
    assert not notes(confidence=None)  # no confidence given
    assert not notes(prior={})  # no prior confidence to compare with
    assert not notes(prior={4: 10})  # a prior for another hypothesis


# ----------------------------------------------------------------------------- optimistic overrides


def test_optimistic_overrides_fire_when_hopeful_choices_outnumber_pessimistic_ones():
    rounds = [
        round_view("H1", "Contradicted", final="Mixed", hypothesis_id=1),  # optimistic
        round_view("H2", "Not enough evidence", final="Supported", hypothesis_id=2),  # optimistic
        round_view("H3", "Mixed", final="Supported", hypothesis_id=3),  # optimistic
        round_view("H4", "Supported", final="Mixed", hypothesis_id=4),  # pessimistic
        round_view("H5", "Mixed", final="Mixed", hypothesis_id=5),  # agreement
        round_view("H6", "Mixed", final=None, hypothesis_id=6),  # no final call yet
    ]
    [note] = of_kind(run(rounds=rounds), "optimistic_overrides")
    assert note.text == (
        "In 3 of your 4 disagreements with the agent you chose the more hopeful verdict"
        " — worth a second look."
    )
    assert note.hypothesis_code is None
    assert note.evidence == {"optimistic": 3, "pessimistic": 1, "disagreements": 4}


def test_optimistic_overrides_need_two_disagreements_and_a_majority():
    one = [round_view("H1", "Contradicted", final="Supported", hypothesis_id=1)]
    assert not of_kind(run(rounds=one), "optimistic_overrides")
    tied = one + [round_view("H2", "Supported", final="Contradicted", hypothesis_id=2)]
    assert not of_kind(run(rounds=tied), "optimistic_overrides")
    two = one + [round_view("H2", "Mixed", final="Supported", hypothesis_id=2)]
    assert of_kind(run(rounds=two), "optimistic_overrides")


# ----------------------------------------------------------------------------- edits moved the verdict


def test_edits_moved_verdict_only_when_the_verdict_differs():
    rounds = [
        round_view("H1", "Mixed", with_edits="Mixed", hypothesis_id=1),
        round_view("H2", "Supported", with_edits="Mixed", hypothesis_id=2),
    ]
    [note] = of_kind(run(rounds=rounds), "edits_moved_verdict")
    assert note.text == "Your edits moved H2 from Supported to Mixed — worth a second look."
    assert note.hypothesis_code == "H2"
    assert note.evidence == {"agent_verdict": "Supported", "with_edits_verdict": "Mixed"}


# ----------------------------------------------------------------------------- the whole mirror


def test_every_note_ends_with_the_fixed_phrase_and_notes_are_ordered():
    interviews = metas(friends={1, 2}, segments={i: "bakeries" for i in range(1, 11)})
    cards = (
        reviewed(sup_acc=9, sup_rej=1, con_acc=2, con_rej=4)  # H1: asymmetric
        + [cv(1, "supports", 0, hypothesis_id=OTHER), cv(2, "supports", 0, hypothesis_id=OTHER)]  # H2: friends
    )
    rounds = [
        round_view("H2", "Not enough evidence", with_edits="Mixed", final="Supported", confidence=80, hypothesis_id=2),
        round_view("H1", "Contradicted", final="Mixed", confidence=50, hypothesis_id=1),
    ]
    goalposts = [{"code": "H2", "versions_after_lock": 1}, {"code": "H1", "versions_after_lock": 3}]
    notes = run(cards, interviews, rounds, goalposts, prior={1: 40, 2: 60}, code_by_id={1: "H1", 2: "H2"})

    assert all(isinstance(n, BiasNote) and n.text.endswith(TAIL) for n in notes)
    assert [(n.hypothesis_code, n.kind) for n in notes] == [
        ("H1", "asymmetric_acceptance"),
        ("H1", "goalpost_moved"),
        ("H1", "belief_stickiness"),
        ("H2", "friends_supporters"),
        ("H2", "goalpost_moved"),
        ("H2", "belief_stickiness"),
        ("H2", "edits_moved_verdict"),
        (None, "segment_concentration"),
        (None, "optimistic_overrides"),
    ]


def test_a_project_with_nothing_to_flag_says_nothing():
    cards = reviewed(sup_acc=5, sup_rej=1, con_acc=4, con_rej=2)
    rounds = [round_view("H1", "Mixed", final="Mixed", confidence=30, hypothesis_id=1)]
    assert run(cards, rounds=rounds, goalposts=[{"code": "H1", "versions_after_lock": 0}], prior={1: 50}) == []
