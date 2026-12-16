"""Challenge a card (Task 16): a revision needs verbatim textual support."""

from evidence.stubs import StubClient
from helpers import pt

from verbatim.domain import Level, Stance
from verbatim.judgment.challenge import UNSUPPORTED_TEXT, ChallengeCard, challenge_card
from verbatim.llm.schemas import ChallengeOut

TURNS = [pt(i, "interviewee" if i % 2 else "interviewer", t) for i, t in enumerate([
    "How much bread do you throw away?",
    "Honestly, about 40 baguettes a day.",
    "Do you track it?",
    "Only in a notebook.",
])]
CARD = ChallengeCard("about 40 baguettes a day", 1, "H1", Stance.SUPPORTS, Level.L4)


def _out(**kw):
    base = {"outcome": "revised", "explanation": "e",
            "revision": {"hypothesis": "H1", "stance": "supports", "level": 3}, "citations": []}
    return ChallengeOut.model_validate({**base, **kw})


def test_revision_without_textual_support_is_upheld():
    stub = StubClient(replies=[_out(citations=[{"turn_id": 1, "quote": "nothing like this"}])])
    out = challenge_card(stub, CARD, TURNS, "This is just politeness")
    assert out.outcome == "upheld" and out.text == UNSUPPORTED_TEXT


def test_revision_citing_the_interviewer_is_upheld():
    stub = StubClient(replies=[_out(citations=[{"turn_id": 0, "quote": "How much bread do you throw away?"}])])
    assert challenge_card(stub, CARD, TURNS, "x").outcome == "upheld"


def test_supported_revision_stands():
    stub = StubClient(replies=[_out(citations=[{"turn_id": 3, "quote": "Only in a notebook."}])])
    out = challenge_card(stub, CARD, TURNS, "x")
    assert (out.outcome, out.new_level, out.cited_turns) == ("revised", 3, [3])


def test_upheld_passes_through_and_founder_text_is_labelled():
    stub = StubClient(replies=[ChallengeOut(outcome="upheld", explanation="Stands.")])
    out = challenge_card(stub, CARD, TURNS, "my claim")
    assert (out.outcome, out.text) == ("upheld", "Stands.")
    assert stub.last_variables["founder_challenge"] == "my claim"
    assert stub.calls[0]["role"] == "strong" and "[1] INTERVIEWEE:" in stub.last_variables["turns"]


def test_unknown_outcome_is_read_as_upheld():
    assert challenge_card(StubClient(replies=[_out(outcome="maybe")]), CARD, TURNS, "x").outcome == "upheld"
