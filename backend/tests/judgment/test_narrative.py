"""Number checking and the narrative fallbacks (Task 17)."""

from evidence.stubs import StubClient

from verbatim.domain import Level, Stance, Verdict
from verbatim.evidence.extract import HypothesisBrief
from verbatim.judgment.narrative import (
    PromptCard,
    check_numbers,
    template_narrative,
    write_narrative,
    write_steelman,
)
from verbatim.judgment.verdict import VerdictFacts, allowed_numbers
from verbatim.llm.client import ProvidersExhausted
from verbatim.llm.schemas import NarrativeOut, SteelmanOut

BRIEF = HypothesisBrief("H2", "Bakers pay", "wtp")
FACTS = VerdictFacts(
    verdict=Verdict.NOT_ENOUGH, S=0.5, C=0.0, n_strong_pos=0, n_strong_neg=0,
    n_interviews_total=3, warnings=["friends_strong", "small_n"], cited_card_ids=[1],
    excluded_by_founder={"supports": 0, "contradicts": 0}, n_counted_cards=1,
)
CARDS = {1: PromptCard(1, "P0", "seg", "friend_family", Level.L1, Stance.SUPPORTS, "we bin 40 baguettes")}


def test_check_numbers_rejects_invented_count():
    assert not check_numbers("5 of 6 bakers pay today", {"0", "6", "3"})


def test_check_numbers_ignores_citations_and_decimal_commas():
    assert check_numbers("Weight 0,5 [C12] and 3 people", {"0.5", "3"})
    assert not check_numbers("80% agree", {"80"})  # a percentage is a different number


def test_numbers_in_cited_quotes_are_allowed():
    stub = StubClient(replies=[NarrativeOut(narrative="One said \"we bin 40 baguettes\" [C1].", cited_cards=[1])])
    assert "40 baguettes" in write_narrative(stub, FACTS, CARDS, BRIEF)


def test_regenerates_once_naming_the_bad_numbers_then_succeeds():
    stub = StubClient(replies=[
        NarrativeOut(narrative="9 bakers pay."), NarrativeOut(narrative="Three interviews, none strong.")
    ])
    assert write_narrative(stub, FACTS, CARDS, BRIEF) == "Three interviews, none strong."
    assert len(stub.calls) == 2 and "CORRECTION" in stub.calls[1]["variables"]["facts"]
    assert "9" in stub.calls[1]["variables"]["facts"]


def test_two_failures_fall_back_to_the_template():
    stub = StubClient(replies=[NarrativeOut(narrative="9 bakers pay.")])
    assert write_narrative(stub, FACTS, CARDS, BRIEF) == template_narrative(FACTS)


def test_llm_error_falls_back_to_the_template():
    stub = StubClient(error=ProvidersExhausted("down"))
    assert write_narrative(stub, FACTS, CARDS, BRIEF) == template_narrative(FACTS)
    assert write_steelman(stub, FACTS, CARDS, BRIEF).cited_card_ids == []


def test_template_uses_only_allowed_numbers():
    assert check_numbers(template_narrative(FACTS), allowed_numbers(FACTS, 3))


def test_steelman_drops_foreign_card_ids():
    stub = StubClient(replies=[SteelmanOut(text="Weak [C1].", cited_cards=[1, 77, 1])])
    s = write_steelman(stub, FACTS, CARDS, BRIEF)
    assert s.cited_card_ids == [1] and s.text == "Weak [C1]."


def test_steelman_with_no_cards_uses_facts_only_without_a_model_call():
    stub = StubClient(replies=[SteelmanOut(text="x")])
    s = write_steelman(stub, FACTS, {}, BRIEF)
    assert stub.calls == [] and "only 0 gave strong support where 3 are needed" in s.text


def test_template_steelman_cites_the_contradicting_cards():
    facts = VerdictFacts(
        verdict=Verdict.NOT_ENOUGH, S=1.5, C=4.0, n_strong_pos=0, n_strong_neg=1,
        n_interviews_total=8, warnings=[], cited_card_ids=[1, 2],
        excluded_by_founder={"supports": 0, "contradicts": 0}, n_counted_cards=2,
    )
    cards = {
        1: CARDS[1],
        2: PromptCard(2, "P1", "seg", "stranger", Level.L4, Stance.CONTRADICTS, "we never pay"),
    }
    s = write_steelman(StubClient(error=ProvidersExhausted("down")), facts, cards, BRIEF)
    assert s.cited_card_ids == [2]
