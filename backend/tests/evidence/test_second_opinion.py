import json

import pytest
from helpers import pt
from pydantic import ValidationError

from verbatim.config import Settings, Thresholds
from verbatim.domain import Level, Stance
from verbatim.evidence.extract import HypothesisBrief
from verbatim.evidence.second_opinion import (
    SecondOpinion,
    apply_second_opinions,
    card_key,
    run_second_opinion,
    select_for_second_opinion,
)
from verbatim.llm.client import LlmOutputError, ProvidersExhausted
from verbatim.llm.prompts import load_prompt
from verbatim.llm.providers import REGISTRY, allowed_chain, family
from verbatim.llm.schemas import SecondOpinionOut

from .stubs import STUB_SECOND_MODEL, StubClient, gc, real_client, second_out, stub_second

T = Settings().t

TURNS = [
    pt(0, "interviewer", "How much bread do you throw away?"),
    pt(1, "interviewee", "Honestly, about 40 baguettes a day, it is painful."),
    pt(2, "interviewer", "And what do you do with it?"),
    pt(3, "interviewee", "We bin it at closing time."),
]
HYPS = [
    HypothesisBrief("H1", "Bakeries throw away a lot of unsold bread", "problem"),
    HypothesisBrief("H2", "Owners would pay for a demand forecast", "wtp"),
]
# Twelve turns, each with a unique marker, for the context-window tests.
LONG = [pt(i, "interviewee" if i % 2 else "interviewer", f"marker-{i}-end") for i in range(12)]


def _keys(cards) -> list[tuple[int, int, int]]:
    return [card_key(c) for c in cards]


# ------------------------------------------------------------------ the second role


def test_cap_is_twenty_percent():
    cards = [gc(level=3, conf=0.5) for _ in range(10)]
    assert len(select_for_second_opinion(cards, Settings().t)) == 2


@pytest.mark.parametrize("provider", ["groq", "ollama"])
def test_second_role_differs_from_strong_family(provider):
    models = REGISTRY[provider].models
    assert family(models["second"][0]) != family(models["strong"][0])


@pytest.mark.parametrize("privacy_mode", ["standard", "sensitive"])
def test_every_routed_second_model_differs_in_family_from_its_providers_strong_model(privacy_mode):
    for provider, model in allowed_chain("second", privacy_mode, True, "interview"):
        assert family(model) != family(REGISTRY[provider].models["strong"][0])


@pytest.mark.parametrize(
    ("model_id", "expected"),
    [
        ("openai/gpt-oss-120b", "gpt-oss"),
        ("llama-3.1-8b-instant", "llama"),
        ("meta-llama/llama-3.3-70b-instruct:free", "llama"),
        ("qwen/qwen3-32b", "qwen"),
        ("qwen3:8b", "qwen"),
        ("gemma3:4b", "gemma"),
        ("google/gemma-3-27b-it:free", "gemma"),
        ("mistral-small-latest", "mistral"),
        ("ministral-8b-latest", "mistral"),
        ("QWEN3:8B", "qwen"),  # case-insensitive
        ("gemini-2.5-flash", "gemini-2.5-flash"),  # unknown: the id itself
    ],
)
def test_family_maps_model_ids(model_id, expected):
    assert family(model_id) == expected


# ------------------------------------------------------------------ the schema


def test_second_opinion_out_reads_the_prompts_hypothesis_key_and_round_trips_through_the_cache():
    raw = {
        "hypothesis": "H1",
        "stance": "contradicts",
        "level": 2,
        "confidence": 0.55,
        "rationale": "A general belief.",
    }
    out = SecondOpinionOut.model_validate_json(json.dumps(raw))
    assert (out.hypothesis_code, out.stance, out.level) == ("H1", Stance.CONTRADICTS, 2)
    assert (
        SecondOpinionOut.model_validate(out.model_dump(mode="json")) == out
    )  # what the cache does
    assert "hypothesis" in SecondOpinionOut.model_json_schema()["properties"]


@pytest.mark.parametrize("raw", ["none", "None", "", "null", None])
def test_second_opinion_no_hypothesis_is_none(raw):
    assert second_out(2, "neutral", hypothesis_code=raw).hypothesis_code is None


@pytest.mark.parametrize("level", [-1, 6])
def test_second_opinion_level_outside_0_to_5_is_a_validation_error(level):
    with pytest.raises(ValidationError):
        second_out(level, "supports")


@pytest.mark.parametrize(("raw", "clamped"), [(1.7, 1.0), (-0.2, 0.0), (0.4, 0.4)])
def test_second_opinion_confidence_is_clamped(raw, clamped):
    assert second_out(2, "supports", confidence=raw).confidence == clamped


def test_second_opinion_rationale_is_trimmed_not_rejected():
    assert len(second_out(2, "supports", rationale="x" * 500).rationale) == 200


# ------------------------------------------------------------------ selection


def test_cap_rounds_up():
    low = [gc(conf=0.1, char_start=i * 100) for i in range(11)]
    assert len(select_for_second_opinion(low, T)) == 3  # ceil(0.2 * 11)
    assert len(select_for_second_opinion(low[:1], T)) == 1


def test_no_cards_selects_nothing():
    assert select_for_second_opinion([], T) == []


def test_low_confidence_comes_first_lowest_first_then_border_cards():
    cards = [
        gc(level=5, conf=0.9, char_start=0),  # sure and not a border level: never
        gc(level=3, conf=0.7, char_start=100),  # border, but sure
        gc(level=4, conf=0.5, char_start=200),  # low
        gc(level=4, conf=0.2, char_start=300),  # lowest
        gc(level=2, conf=0.65, char_start=400),  # border
        gc(level=5, conf=0.95, char_start=500),
        gc(level=1, conf=0.9, char_start=600),
        gc(level=0, conf=0.9, char_start=700),
        gc(level=4, conf=0.8, char_start=800),
        gc(level=4, conf=0.8, char_start=900),
    ]
    picked = select_for_second_opinion(cards, T)
    assert [c.char_start for c in picked] == [300, 200]  # cap 2: both low ones, lowest first
    cards[2] = gc(level=4, conf=0.9, char_start=200)  # now only one low-confidence card
    picked = select_for_second_opinion(cards, T)
    assert [c.char_start for c in picked] == [300, 400]  # border (lowest confidence) fills it


def test_border_levels_are_two_and_three_only_and_the_lowest_confidence_goes_first():
    cards = [
        gc(level=3, conf=0.9, char_start=0),
        gc(level=2, conf=0.7, char_start=100),
        gc(level=4, conf=0.9, char_start=200),
        gc(level=1, conf=0.9, char_start=300),
        gc(level=3, conf=0.8, char_start=400),
    ]
    picked = select_for_second_opinion(cards, Thresholds(second_opinion_cap=1.0))
    assert [c.char_start for c in picked] == [100, 400, 0]


def test_low_confidence_is_strictly_below_the_threshold():
    cards = [gc(level=4, conf=T.second_opinion_conf)]
    assert select_for_second_opinion(cards, T) == []
    assert len(select_for_second_opinion([gc(level=4, conf=0.59)], T)) == 1


def test_thresholds_come_from_settings():
    cards = [gc(level=4, conf=0.8, char_start=i * 100) for i in range(4)]
    assert select_for_second_opinion(cards, T) == []
    wide = Thresholds(second_opinion_conf=0.9, second_opinion_cap=0.5)
    assert len(select_for_second_opinion(cards, wide)) == 2


def test_cards_whose_wording_differs_beyond_typography_are_always_selected_beyond_the_cap():
    cards = [gc(level=5, conf=0.95, char_start=i * 100) for i in range(10)]
    for i in (2, 5, 7):
        cards[i] = gc(
            level=5,
            conf=0.95,
            method="fuzzy",
            quote="about 40 baguettes a day",
            llm_quote="roughly forty baguettes daily",
            char_start=i * 100,
        )
    picked = select_for_second_opinion(cards, T)  # cap is 2, three must-haves
    assert [c.char_start for c in picked] == [200, 500, 700]


def test_wording_cards_take_cap_slots_before_low_confidence_cards():
    cards = [gc(level=4, conf=0.2, char_start=i * 100) for i in range(10)]
    cards[6] = gc(
        level=4, conf=0.9, method="fuzzy", quote="a b c", llm_quote="a b d", char_start=600
    )
    picked = select_for_second_opinion(cards, T)  # cap 2
    assert [c.char_start for c in picked] == [600, 0]


def test_fuzzy_match_that_differs_only_in_typography_is_not_special():
    card = gc(
        level=5,
        conf=0.95,
        method="fuzzy",
        quote="it's painful... really",
        llm_quote="It’s painful… really",
    )
    assert select_for_second_opinion([card], T) == []


def test_no_card_is_selected_twice():
    both = gc(
        level=3,
        conf=0.1,
        method="fuzzy",
        quote="a b c",
        llm_quote="x y z",
        char_start=300,
    )
    cards = [gc(level=5, conf=0.9, char_start=i * 100) for i in range(3)] + [both]
    cards.append(gc(level=3, conf=0.3, char_start=400))
    picked = select_for_second_opinion(cards, Thresholds(second_opinion_cap=1.0))
    assert _keys(picked).count(card_key(both)) == 1
    assert _keys(picked) == [card_key(both), card_key(cards[-1])]


def test_selection_does_not_modify_the_cards():
    cards = [gc(level=3, conf=0.5, char_start=i * 100) for i in range(5)]
    before = list(cards)
    select_for_second_opinion(cards, T)
    assert cards == before


# ------------------------------------------------------------------ running it


def test_disagreement_flags_needs_eye_without_averaging():
    card = gc(level=3)
    ops = run_second_opinion(stub_second(level=1, stance="supports"), [card], TURNS, HYPS)
    assert ops[0].agrees is False and ops[0].level == 1
    (flagged,) = apply_second_opinions([card], ops)
    assert flagged.needs_eye is True and flagged.level == Level.L3  # the first grade is kept


def test_opinion_records_key_model_level_stance_and_hypothesis():
    card = gc(level=3, turn_idx=1, char_start=10, quote="about 40 baguettes a day")
    spy = stub_second(level=2, stance="neutral", hypothesis_code="H2")
    (op,) = run_second_opinion(spy, [card], TURNS, HYPS)
    assert op == SecondOpinion(
        card_key=(1, 10, 10 + len("about 40 baguettes a day")),
        model=STUB_SECOND_MODEL,
        level=Level.L2,
        stance=Stance.NEUTRAL,
        hypothesis_code="H2",
        agrees=False,
        independent=True,
    )
    assert isinstance(op.level, Level) and isinstance(op.stance, Stance)


@pytest.mark.parametrize(
    ("level", "stance", "agrees"),
    [
        (3, "supports", True),
        (4, "supports", False),  # level differs
        (3, "contradicts", False),  # stance differs
        (0, "neutral", False),  # both differ
    ],
)
def test_agrees_only_when_level_and_stance_both_match(level, stance, agrees):
    card = gc(level=3, stance="supports")
    (op,) = run_second_opinion(stub_second(level, stance), [card], TURNS, HYPS)
    assert op.agrees is agrees


def test_agreement_does_not_depend_on_the_second_graders_confidence():
    card = gc(level=3, stance="supports", hypothesis_code="H1", conf=0.2)
    (op,) = run_second_opinion(stub_second(3, "supports", confidence=0.1), [card], TURNS, HYPS)
    assert op.agrees is True


def test_different_hypothesis_is_disagreement():
    card = gc(level=3, stance="supports", hypothesis_code="H1")
    spy = stub_second(3, "supports", hypothesis_code="H2")  # same level and stance
    (op,) = run_second_opinion(spy, [card], TURNS, HYPS)
    assert op.agrees is False and op.hypothesis_code == "H2"
    (flagged,) = apply_second_opinions([card], [op])
    assert flagged.needs_eye is True and flagged.hypothesis_code == "H1"  # grade kept, not merged


@pytest.mark.parametrize(
    ("card_code", "second_code", "agrees"),
    [
        ("H1", "H1", True),
        ("H1", "h1", True),  # case does not matter
        ("H1", " H1 ", True),
        (None, None, True),
        (None, "none", True),  # "none" is no hypothesis
        (None, "None", True),
        ("none", None, True),  # a "none" string on the card side is also no hypothesis
        ("None", "none", True),
        ("H1", None, False),
        ("H1", "none", False),
        (None, "H1", False),
        ("H1", "H2", False),
        (
            None,
            "H9",
            True,
        ),  # a code that is not in the briefs counts as no hypothesis, as in extract
        ("H1", "H9", False),
    ],
)
def test_hypothesis_codes_are_compared_after_normalising_none_and_case(
    card_code, second_code, agrees
):
    card = gc(level=3, stance="supports", hypothesis_code=card_code)
    spy = stub_second(3, "supports", hypothesis_code=second_code)
    (op,) = run_second_opinion(spy, [card], TURNS, HYPS)
    assert op.agrees is agrees
    assert op.hypothesis_code in (None, "H1", "H2")  # stored as the briefs' own code, or None


def test_the_call_uses_the_second_role_on_interview_content():
    spy = stub_second(3, "supports")
    run_second_opinion(spy, [gc()], TURNS, HYPS, interview_id=7)
    (call,) = spy.calls
    assert call["role"] == "second" and call["content"] == "interview"
    assert call["prompt_id"] == "second_opinion" and call["step"] == "second_opinion"
    assert call["schema"] is SecondOpinionOut and call["interview_id"] == 7


def test_the_prompt_gets_the_transcript_wording_the_hypotheses_and_nothing_of_the_first_grade():
    card = gc(
        level=4,
        conf=0.31,
        quote="about 40 baguettes a day",
        llm_quote="roughly forty baguettes daily",
        method="fuzzy",
        rationale="ZZZ-first-grader-rationale",
        stance="contradicts",
    )
    spy = stub_second(4, "contradicts")
    run_second_opinion(spy, [card], TURNS, HYPS)
    variables = spy.last_variables
    assert set(variables) == load_prompt("second_opinion").placeholders
    assert variables["quote"] == "about 40 baguettes a day"
    assert variables["hypotheses"].splitlines() == [
        "H1 (problem): Bakeries throw away a lot of unsold bread",
        "H2 (wtp): Owners would pay for a demand forecast",
    ]
    rendered = spy.calls[0]["rendered"]
    for private in ("ZZZ-first-grader-rationale", "roughly forty", "0.31"):
        assert private not in rendered


def test_context_is_the_cards_turn_plus_or_minus_three_turns_and_marks_the_speaker():
    card = gc(turn_idx=5)
    spy = stub_second(3, "supports")
    run_second_opinion(spy, [card], LONG, HYPS)
    lines = spy.last_variables["turns"].splitlines()
    assert [line.split("]")[0] for line in lines] == [f"[{i}" for i in range(2, 9)]
    assert (
        lines[0] == "[2] INTERVIEWER: marker-2-end" and lines[3] == "[5] INTERVIEWEE: marker-5-end"
    )


@pytest.mark.parametrize(("turn_idx", "first", "last"), [(1, 0, 4), (10, 7, 11), (0, 0, 3)])
def test_context_is_clipped_at_the_ends_of_the_transcript(turn_idx, first, last):
    spy = stub_second(3, "supports")
    run_second_opinion(spy, [gc(turn_idx=turn_idx)], LONG, HYPS)
    lines = spy.last_variables["turns"].splitlines()
    assert [int(line[1 : line.index("]")]) for line in lines] == list(range(first, last + 1))


def test_one_call_per_card_and_opinions_follow_card_order():
    cards = [gc(level=3, char_start=0), gc(level=4, char_start=100), gc(level=2, char_start=200)]
    spy = stub_second(
        0,
        "neutral",
        replies=[second_out(3, "supports"), second_out(1, "supports"), second_out(2, "supports")],
    )
    ops = run_second_opinion(spy, cards, TURNS, HYPS)
    assert len(spy.calls) == 3
    assert _keys(cards) == [op.card_key for op in ops]
    assert [op.agrees for op in ops] == [True, False, True]
    assert [call["variables"]["quote"] for call in spy.calls] == [c.quote for c in cards]


def test_no_cards_means_no_call():
    spy = stub_second(3, "supports")
    assert run_second_opinion(spy, [], TURNS, HYPS) == []
    assert spy.calls == []


def test_empty_hypothesis_list_still_renders_a_prompt():
    spy = stub_second(3, "supports")
    run_second_opinion(spy, [gc()], TURNS, [])
    assert spy.last_variables["hypotheses"]


@pytest.mark.parametrize("error", [LlmOutputError("bad json"), ProvidersExhausted("none left")])
def test_a_failed_call_propagates_instead_of_passing_for_a_full_second_opinion(error):
    cards = [gc(char_start=0), gc(char_start=100)]
    spy = StubClient(error=error)
    with pytest.raises(type(error)):
        run_second_opinion(spy, cards, TURNS, HYPS)


def test_a_missing_run_log_entry_is_an_error_not_a_guess():
    spy = stub_second(3, "supports")
    spy.runlog.entries.clear()
    complete = spy.complete_json

    def forget(*args, **kwargs):
        reply = complete(*args, **kwargs)
        spy.runlog.entries.clear()
        return reply

    spy.complete_json = forget
    with pytest.raises(RuntimeError, match="run log"):
        run_second_opinion(spy, [gc()], TURNS, HYPS)


# ------------------------------------------------------------------ independence


def test_same_family_after_fallback_is_not_independent():
    # The first grade fell back to Ollama (qwen3:8b); the second opinion ran on Groq (qwen).
    card = gc(level=3, stance="supports", model="qwen3:8b")
    spy = StubClient(replies=[second_out(3, "supports")], model="qwen/qwen3-32b")
    (op,) = run_second_opinion(spy, [card], TURNS, HYPS)
    assert op.agrees is True and op.independent is False
    (flagged,) = apply_second_opinions([card], [op])
    assert flagged.needs_eye is True  # fail closed: agreement of one family proves nothing
    assert flagged.level == Level.L3  # the grade itself is untouched


def test_cross_family_agreement_is_independent():
    card = gc(level=3, stance="supports", model="openai/gpt-oss-120b")
    spy = StubClient(replies=[second_out(3, "supports")], model="qwen/qwen3-32b")
    (op,) = run_second_opinion(spy, [card], TURNS, HYPS)
    assert op.agrees is True and op.independent is True
    (kept,) = apply_second_opinions([card], [op])
    assert kept.needs_eye is False


@pytest.mark.parametrize(
    ("first_model", "second_model", "independent"),
    [
        ("openai/gpt-oss-120b", "qwen/qwen3-32b", True),  # Groq strong vs second
        ("qwen3:8b", "gemma3:4b", True),  # Ollama strong vs second
        ("openai/gpt-oss-120b", "gemma3:4b", True),  # mixed providers, still two families
        ("qwen3:8b", "qwen/qwen3-32b", False),  # the fallback case
        ("QWEN3:8B", "qwen/qwen3-32b", False),  # case does not matter
        ("meta-llama/llama-3.3-70b", "llama-3.1-8b-instant", False),
        ("some-model-x", "some-model-x", False),  # an unknown id is its own family
        ("some-model-x", "some-model-y", True),
    ],
)
def test_independent_means_the_two_models_are_different_families(
    first_model, second_model, independent
):
    spy = StubClient(replies=[second_out(3, "supports")], model=second_model)
    (op,) = run_second_opinion(spy, [gc(model=first_model)], TURNS, HYPS)
    assert op.independent is independent


def test_a_disagreement_is_flagged_whether_or_not_the_graders_were_independent():
    cards = [gc(level=3, char_start=0), gc(level=3, char_start=100)]
    ops = [
        SecondOpinion(card_key(cards[0]), "m", Level.L1, Stance.SUPPORTS, "H1", False, True),
        SecondOpinion(card_key(cards[1]), "m", Level.L1, Stance.SUPPORTS, "H1", False, False),
    ]
    assert [c.needs_eye for c in apply_second_opinions(cards, ops)] == [True, True]


# ------------------------------------------------------------------ applying it


def test_apply_flags_only_disagreeing_cards_and_leaves_every_grade_alone():
    cards = [gc(level=3, char_start=0), gc(level=4, char_start=100), gc(level=2, char_start=200)]
    ops = [
        SecondOpinion(card_key(cards[0]), "m", Level.L3, Stance.SUPPORTS, "H1", True, True),
        SecondOpinion(card_key(cards[1]), "m", Level.L1, Stance.CONTRADICTS, "H1", False, True),
    ]
    out = apply_second_opinions(cards, ops)
    assert [c.needs_eye for c in out] == [False, True, False]  # the third has no opinion
    assert out[1].level == Level.L4 and out[1].stance == Stance.SUPPORTS  # never averaged
    assert out[0] is cards[0] and out[2] is cards[2]
    assert cards[1].needs_eye is False  # input untouched (frozen)


def test_apply_never_clears_an_existing_flag():
    card = gc(level=3, needs_eye=True)
    agree = SecondOpinion(card_key(card), "m", Level.L3, Stance.SUPPORTS, "H1", True, True)
    assert apply_second_opinions([card], [agree])[0].needs_eye is True


def test_apply_with_no_opinions_returns_the_cards_in_order():
    cards = [gc(char_start=0), gc(char_start=100)]
    assert apply_second_opinions(cards, []) == cards


# ------------------------------------------------------------------ with the real client


def test_real_client_routes_the_second_role_to_the_second_model(tmp_path):
    reply = {
        "hypothesis": "H1",
        "stance": "supports",
        "level": 4,
        "confidence": 0.8,
        "rationale": "A concrete amount.",
    }
    client, calls = real_client(tmp_path, reply)
    strong = REGISTRY["groq"].models["strong"][0]
    cards = [
        gc(level=3, model=strong),
        gc(level=4, quote="we bin it at closing time", turn_idx=3, model=strong),
    ]
    ops = run_second_opinion(client, cards, TURNS, HYPS, interview_id=1)
    assert [op.agrees for op in ops] == [False, True]
    assert all(op.independent for op in ops)  # gpt-oss graded first, qwen second
    assert {op.model for op in ops} == {REGISTRY["groq"].models["second"][0]}
    assert len(calls) == 2
    assert client.runlog.last().step == "second_opinion"
