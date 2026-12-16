"""Talk ratio: the share of the spoken words that are the interviewer's."""

import re
from collections.abc import Iterable

from verbatim.domain import ParsedTurn, Speaker

_WORD = re.compile(r"\w+")


def word_count(text: str) -> int:
    """Words in `text`: runs of word characters, so "Hello, world!" is 2 and "[PERSON_1]" is 1."""
    return len(_WORD.findall(text))


def talk_ratio(turns: Iterable[ParsedTurn]) -> float:
    """Interviewer words over interviewer plus interviewee words; 0.0 when there are none.

    Turns of an unknown speaker count for neither side: nobody could say whose words they are.
    """
    interviewer = interviewee = 0
    for turn in turns:
        if turn.speaker == Speaker.INTERVIEWER:
            interviewer += word_count(turn.text)
        elif turn.speaker == Speaker.INTERVIEWEE:
            interviewee += word_count(turn.text)
    total = interviewer + interviewee
    return interviewer / total if total else 0.0
