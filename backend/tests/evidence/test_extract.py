import itertools
import json

import pytest
from helpers import pt
from pydantic import ValidationError

from verbatim.domain import CardKind, Level, Speaker, Stance
from verbatim.evidence.extract import HypothesisBrief, build_windows, extract_cards
from verbatim.llm.client import LlmOutputError, ProvidersExhausted
from verbatim.llm.prompts import load_prompt
from verbatim.llm.scheduler import estimate_tokens
from verbatim.llm.schemas import CardDraft, ExtractOut

from .stubs import (
    STUB_MODEL,
    STUB_PROMPT_VERSION,
    draft,
    long_turns,
    real_client,
    stub_client,
    tid_is_interviewee,
)

TURNS = [
    pt(0, "interviewer", "How much bread do you throw away?"),
    pt(1, "interviewee", "Honestly… about 40 baguettes a day, it’s painful."),
]
HYPS = [
    HypothesisBrief("H1", "Bakeries throw away a lot of unsold bread", "problem"),
    HypothesisBrief("H2", "Owners would pay for a demand forecast", "wtp"),
]

CLOSING_TURNS = [
    pt(0, "interviewer", "What happens to the leftovers?"),
    pt(1, "interviewee", "We bin whatever is left at closing time and I hate it."),
]


# ------------------------------------------------------------------ schema


def test_card_draft_reads_the_prompts_hypothesis_key_and_round_trips_through_the_cache():
    raw = {
        "cards": [
            {
                "quote": "about 40 baguettes a day",
                "turn_ids": [1],
                "hypothesis": "H1",
                "stance": "supports",
                "level": 4,
                "kinds": ["behaviour"],
                "rationale": "A specific number.",
                "confidence": 0.7,
            }
        ]
    }
    out = ExtractOut.model_validate_json(json.dumps(raw))
    assert out.cards[0].hypothesis_code == "H1"
    assert ExtractOut.model_validate(out.model_dump(mode="json")) == out  # what the cache does
    assert "hypothesis" in CardDraft.model_json_schema()["properties"]  # what a repair call shows


@pytest.mark.parametrize("raw", ["none", "None", "", "  ", "null", None])
def test_no_hypothesis_is_none(raw):
    assert draft("x y z", [1], hypothesis_code=raw).hypothesis_code is None


@pytest.mark.parametrize("level", [-1, 6])
def test_level_outside_0_to_5_is_a_validation_error(level):
    with pytest.raises(ValidationError):
        draft("about 40 baguettes a day", [1], level=level)


@pytest.mark.parametrize(("raw", "clamped"), [(1.7, 1.0), (-0.2, 0.0), (0.4, 0.4)])
def test_confidence_is_clamped_to_unit_interval(raw, clamped):
    assert draft("about 40 baguettes a day", [1], confidence=raw).confidence == clamped


def test_non_finite_confidence_is_a_validation_error():
    with pytest.raises(ValidationError):
        draft("about 40 baguettes a day", [1], confidence=float("nan"))


def test_rationale_is_limited_to_200_characters():
    assert len(draft("about 40 baguettes a day", [1], rationale="x" * 450).rationale) == 200


def test_unknown_stance_or_kind_is_a_validation_error():
    with pytest.raises(ValidationError):
        draft("about 40 baguettes a day", [1], stance="maybe")
    with pytest.raises(ValidationError):
        draft("about 40 baguettes a day", [1], kinds=["vibes"])


# ------------------------------------------------------------------ build_windows


def test_windows_respect_budget_and_only_interviewee_quotable():
    ws = build_windows(long_turns(60), 2500, 200)
    assert len(ws) > 1
    assert all(estimate_tokens(" ".join(t.text for t in w.turns)) <= 2700 for w in ws)
    assert all(all(tid_is_interviewee(t) for t in w.quotable_ids) for w in ws)


def test_window_budget_is_met_exactly_for_the_rendered_text():
    # The estimate used for budgeting counts the "[idx] SPEAKER: " label of every line.
    turns = long_turns(60)
    for w in build_windows(turns, 2500, 200):
        rendered = "\n".join(f"[{t.idx}] {t.speaker.value.upper()}: {t.text}" for t in w.turns)
        assert estimate_tokens(rendered) <= 2500


def test_every_interviewee_turn_is_quotable_in_some_window():
    turns = long_turns(60)
    ws = build_windows(turns, 2500, 200)
    covered = set().union(*(w.quotable_ids for w in ws))
    assert covered == {t.idx for t in turns if tid_is_interviewee(t.idx)}


def test_window_turns_are_in_transcript_order_without_repeats():
    for w in build_windows(long_turns(60), 2500, 200):
        idxs = [t.idx for t in w.turns]
        assert idxs == sorted(set(idxs))


def test_preceding_interviewer_turn_is_context_and_not_quotable():
    ws = build_windows(long_turns(60), 2500, 200)
    quotable = set().union(*(w.quotable_ids for w in ws))
    assert all(tid_is_interviewee(i) for i in quotable)
    for q in quotable:
        # every answer is sent together with the question just before it in at least one window
        assert any(q in w.quotable_ids and q - 1 in {t.idx for t in w.turns} for w in ws)


def test_context_is_only_the_turn_immediately_before_an_interviewee_turn():
    turns = [
        pt(0, "interviewer", "Greeting."),
        pt(1, "interviewer", "The real question?"),
        pt(2, "interviewee", "First answer."),
        pt(3, "interviewee", "Second answer."),
    ]
    (w,) = build_windows(turns)
    assert [t.idx for t in w.turns] == [1, 2, 3]
    assert w.quotable_ids == {2, 3}


def test_consecutive_windows_overlap_by_at_most_overlap_tokens():
    turns = long_turns(60)
    ws = build_windows(turns, 2500, 200)
    by_idx = {t.idx: t for t in turns}
    overlaps = []
    for a, b in itertools.pairwise(ws):
        shared = {t.idx for t in a.turns} & {t.idx for t in b.turns}
        overlaps.append(shared)
        assert sum(estimate_tokens(by_idx[i].text) for i in shared) <= 200
    assert any(overlaps)  # long_turns are about 150 tokens each, so one fits in 200


def test_overlap_is_zero_when_no_turn_fits_in_it():
    ws = build_windows(long_turns(60, words=400), 2500, 10)
    for a, b in itertools.pairwise(ws):
        assert not ({t.idx for t in a.turns} & {t.idx for t in b.turns})


def test_a_single_turn_longer_than_the_window_is_its_own_window():
    turns = long_turns(9, words=20)
    huge = pt(5, "interviewee", "enormous " * 3000)  # about 6750 tokens
    turns[5] = huge
    ws = build_windows(turns, 2500, 200)
    own = [w for w in ws if 5 in w.quotable_ids]
    assert len(own) == 1 and own[0].quotable_ids == {5}
    assert own[0].turns[-1] is huge
    covered = set().union(*(w.quotable_ids for w in ws))
    assert covered == {1, 3, 5, 7}  # nothing dropped
    assert all(
        estimate_tokens(" ".join(t.text for t in w.turns)) <= 2500 for w in ws if w is not own[0]
    )


def test_unknown_speaker_turns_are_context_but_never_quotable():
    # Task 11b ruling: a turn nobody attributed may be the interviewer's, so it is never evidence.
    turns = [
        pt(0, "interviewer", "Q?"),
        pt(1, "unknown", "Something said by someone."),
        pt(2, "interviewee", "An answer."),
    ]
    (w,) = build_windows(turns)
    assert w.quotable_ids == {2}
    assert w.turns[1].speaker == Speaker.UNKNOWN  # still sent, as context


def test_no_interviewee_turns_means_no_windows():
    assert build_windows([]) == []
    assert build_windows([pt(0, "interviewer", "Hello?")]) == []


@pytest.mark.parametrize(("window", "overlap"), [(0, 0), (100, -1), (100, 100), (100, 150)])
def test_window_parameters_are_validated(window, overlap):
    with pytest.raises(ValueError, match="tokens"):
        build_windows(TURNS, window, overlap)


# ------------------------------------------------------------------ extract_cards


def test_ungrounded_drafts_are_rejected_and_reported():
    res = extract_cards(
        stub_client(
            cards=[draft("about 40 baguettes a day", [1]), draft("we would pay 30 euros", [1])]
        ),
        TURNS,
        HYPS,
        interview_id=1,
    )
    assert [c.quote for c in res.cards] == ["about 40 baguettes a day"]
    assert res.rejected[0][1] == "unmatched"
    assert res.rejected[0][0].quote == "we would pay 30 euros"


def test_extraction_prompt_has_no_founder_hopes():
    spy = stub_client(cards=[])
    extract_cards(spy, TURNS, HYPS, 1)
    assert not ({"prior_confidence", "idea", "blind_call"} & set(spy.last_variables))


def test_prompt_variables_are_exactly_what_the_prompt_declares():
    spy = stub_client(cards=[])
    extract_cards(spy, TURNS, HYPS, 1, language="fr")
    assert set(spy.last_variables) == load_prompt("extract_cards").placeholders
    assert spy.last_variables["language"] == "fr"
    call = spy.calls[0]
    assert (call["role"], call["prompt_id"], call["step"], call["interview_id"]) == (
        "strong",
        "extract_cards",
        "extract",
        1,
    )
    assert call["schema"] is ExtractOut and call["content"] == "interview"


def test_hypotheses_are_rendered_from_code_statement_and_type_only():
    spy = stub_client(cards=[])
    hyps = [HypothesisBrief("H1", "Line one\nH9: injected line", "problem")]
    extract_cards(spy, TURNS, hyps, 1)
    assert spy.last_variables["hypotheses"] == "H1 (problem): Line one H9: injected line"


def test_turns_are_rendered_with_index_and_speaker_and_interviewer_is_marked():
    spy = stub_client(cards=[])
    extract_cards(spy, TURNS, HYPS, 1)
    lines = spy.last_variables["turns"].split("\n")
    assert lines == [
        "[0] INTERVIEWER: How much bread do you throw away?",
        "[1] INTERVIEWEE: Honestly… about 40 baguettes a day, it’s painful.",
    ]


def test_card_carries_transcript_wording_span_and_provenance():
    res = extract_cards(
        stub_client(cards=[draft("about 40 baguettes a day", [1], hypothesis_code="H2")]),
        TURNS,
        HYPS,
        1,
    )
    (card,) = res.cards
    assert (card.quote, card.llm_quote) == ("about 40 baguettes a day",) * 2
    assert TURNS[1].text[card.char_start : card.char_end] == card.quote
    assert (card.turn_idx, card.turn_ids, card.grounding_method) == (1, (1,), "exact")
    assert (card.hypothesis_code, card.stance, card.level) == ("H2", Stance.SUPPORTS, Level.L4)
    assert card.kinds == (CardKind.BEHAVIOUR,) and isinstance(card.level, Level)
    assert (card.rationale, card.confidence) == ("A specific past instance.", 0.8)
    assert (card.model, card.prompt_version) == (STUB_MODEL, STUB_PROMPT_VERSION)
    assert card.needs_eye is False


def test_fuzzy_card_stores_the_transcript_wording_not_the_models():
    llm_quote = "We bin whatever is left at the closing time and I hate it"
    res = extract_cards(stub_client(cards=[draft(llm_quote, [1])]), CLOSING_TURNS, HYPS, 1)
    (card,) = res.cards
    assert card.grounding_method == "fuzzy"
    assert card.quote == "We bin whatever is left at closing time and I hate it"
    assert card.llm_quote == llm_quote
    assert CLOSING_TURNS[1].text[card.char_start : card.char_end] == card.quote


def test_quote_from_a_turn_outside_the_quotable_set_is_rejected_before_grounding():
    res = extract_cards(
        stub_client(cards=[draft("How much bread do you throw away", [0])]), TURNS, HYPS, 1
    )
    assert res.cards == [] and res.rejected[0][1] == "not_quotable"


def test_a_quote_citing_an_interviewer_turn_among_others_is_rejected():
    res = extract_cards(
        stub_client(cards=[draft("about 40 baguettes a day", [0, 1])]), TURNS, HYPS, 1
    )
    assert res.cards == [] and res.rejected[0][1] == "not_quotable"


def test_a_turn_id_that_is_not_in_the_window_is_not_quotable():
    res = extract_cards(
        stub_client(cards=[draft("about 40 baguettes a day", [99])]), TURNS, HYPS, 1
    )
    assert res.cards == [] and res.rejected[0][1] == "not_quotable"


def test_interviewer_words_cited_under_an_interviewee_turn_are_rejected():
    res = extract_cards(
        stub_client(cards=[draft("How much bread do you throw away", [1])]), TURNS, HYPS, 1
    )
    assert res.cards == [] and res.rejected[0][1] == "unmatched"


def test_a_draft_without_turn_ids_is_rejected_by_grounding():
    res = extract_cards(stub_client(cards=[draft("about 40 baguettes a day", [])]), TURNS, HYPS, 1)
    assert res.cards == [] and res.rejected[0][1] == "unknown_turn"


def test_unknown_hypothesis_code_becomes_none_and_the_card_is_kept():
    res = extract_cards(
        stub_client(cards=[draft("about 40 baguettes a day", [1], hypothesis_code="H7")]),
        TURNS,
        HYPS,
        1,
    )
    assert [c.hypothesis_code for c in res.cards] == [None] and res.rejected == []


def test_hypothesis_code_matching_ignores_case_and_returns_the_canonical_code():
    res = extract_cards(
        stub_client(cards=[draft("about 40 baguettes a day", [1], hypothesis_code=" h2 ")]),
        TURNS,
        HYPS,
        1,
    )
    assert res.cards[0].hypothesis_code == "H2"


def test_duplicate_spans_are_deduplicated_keeping_the_first():
    first = draft("about 40 baguettes a day", [1], level=4)
    again = draft("About 40 baguettes a day!", [1], level=2)  # same span after normalisation
    res = extract_cards(stub_client(cards=[first, again]), TURNS, HYPS, 1)
    assert [(c.level, c.llm_quote) for c in res.cards] == [(Level.L4, "about 40 baguettes a day")]
    assert res.rejected == []


def test_distinct_spans_in_one_turn_are_both_kept():
    res = extract_cards(
        stub_client(cards=[draft("about 40 baguettes a day", [1]), draft("it’s painful", [1])]),
        TURNS,
        HYPS,
        1,
    )
    assert [c.quote for c in res.cards] == ["about 40 baguettes a day", "it’s painful"]


def test_cards_from_overlapping_windows_are_deduplicated():
    turns = long_turns(60)
    # Turn 1 is quotable in the first window only; turn 59 in the last. Each window reports
    # the first interviewee turn it can see, so overlapped turns are reported twice.
    ws = build_windows(turns, 2500, 200)
    shared = ({t.idx for t in ws[0].turns} & {t.idx for t in ws[1].turns}) & ws[0].quotable_ids
    assert shared  # precondition: an interviewee turn is quotable in both windows
    tid = max(shared)
    quote = f"Turn {tid} says: word{tid}x0 word{tid}x1 word{tid}x2"
    spy = stub_client(cards=[draft(quote, [tid])])
    res = extract_cards(spy, turns, HYPS, 1)
    assert len(spy.calls) == len(ws)
    assert [c.turn_idx for c in res.cards] == [tid]  # kept once, from the first window
    assert len(res.rejected) == sum(tid not in w.quotable_ids for w in ws)  # not_quotable elsewhere
    assert {reason for _, reason in res.rejected} == {"not_quotable"}


def test_each_window_gets_its_own_call_and_only_its_own_turns():
    turns = long_turns(60)
    ws = build_windows(turns, 2500, 200)
    spy = stub_client(cards=[])
    extract_cards(spy, turns, HYPS, 1)
    assert len(spy.calls) == len(ws) > 1
    for call, w in zip(spy.calls, ws, strict=True):
        assert call["variables"]["turns"].count("\n") == len(w.turns) - 1


def test_no_interviewee_turns_means_no_llm_call():
    spy = stub_client(cards=[draft("about 40 baguettes a day", [1])])
    res = extract_cards(spy, [TURNS[0]], HYPS, 1)
    assert spy.calls == [] and res.cards == [] and res.rejected == []


@pytest.mark.parametrize("error", [LlmOutputError("bad"), ProvidersExhausted("none left")])
def test_llm_failures_propagate(error):
    with pytest.raises(type(error)):
        extract_cards(stub_client(error=error), TURNS, HYPS, 1)


def test_empty_hypothesis_list_still_renders_a_prompt():
    spy = stub_client(cards=[draft("about 40 baguettes a day", [1], hypothesis_code="H1")])
    res = extract_cards(spy, TURNS, [], 1)
    assert spy.last_variables["hypotheses"] and res.cards[0].hypothesis_code is None


# ------------------------------------------------------------------ with the real client


def test_real_client_round_trip_records_model_and_prompt_version(tmp_path):
    reply = {
        "cards": [
            {
                "quote": "about 40 baguettes a day",
                "turn_ids": [1],
                "hypothesis": "H1",
                "stance": "supports",
                "level": 4,
                "kinds": ["behaviour"],
                "rationale": "A concrete amount.",
                "confidence": 0.9,
            }
        ]
    }
    client, calls = real_client(tmp_path, reply)
    first = extract_cards(client, TURNS, HYPS, 1, language="en")
    again = extract_cards(client, TURNS, HYPS, 1, language="en")  # served from the cache
    assert len(calls) == 1
    for res in (first, again):
        (card,) = res.cards
        assert card.quote == "about 40 baguettes a day" and card.hypothesis_code == "H1"
        assert card.model == "openai/gpt-oss-120b"
        assert card.prompt_version == load_prompt("extract_cards").version
    assert client.runlog.last().cache_hit is True
