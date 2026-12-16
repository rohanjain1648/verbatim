"""The question linter (spec 4 step 3, 7.1 step 7): leading, hypothetical and pitching questions.

Used twice: on the interviewer's questions in a finished transcript, and on the founder's own
interview script before the interview. A cheap pattern (`HYPOTHETICAL_RE`) flags the obvious
hypotheticals without a model call; the rest go to a fast model in batches. The model reads the
questions only, never the answers. Its advice is a rewrite suggestion, never applied.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from verbatim.llm.client import LlmClient
from verbatim.llm.schemas import ClassifyQuestionsOut

QuestionKind = Literal["leading", "hypothetical", "pitch", "ok"]

BATCH_SIZE = 20  # questions per model call
MAX_SCRIPT_QUESTIONS = 100  # a longer script is refused: it would cost one call per 20 questions

HYPOTHETICAL_RE = re.compile(
    r"\b(?:would you|will you|imagine|imaginez|if there (?:was|were)"
    r"|utiliseriez|paieriez|achèteriez)",
    re.IGNORECASE,
)

# The prompt's flag names; "pitching" is the prompt's word for the kind stored as "pitch".
_FLAG_KINDS: dict[str, QuestionKind] = {
    "leading": "leading",
    "hypothetical": "hypothetical",
    "pitching": "pitch",
    "pitch": "pitch",
}

_SENTENCE_BREAK = re.compile(r"(?<=[.!?…])\s+")
_LIST_MARK = re.compile(r"^\s*(?:\d+[.)]|[-*•])\s+")
_NUMBERED = re.compile(r"^\s*\d+[.)]\s+")
_CLOSERS = "\"'»”’) "


class ScriptTooLong(ValueError):
    """The script has more than `MAX_SCRIPT_QUESTIONS` questions."""


@dataclass(frozen=True)
class QuestionFlag:
    """A question and what is wrong with it (`kind` "ok": nothing), with a suggested rewrite."""

    text: str
    kind: QuestionKind
    rewrite: str | None = None


def one_line(text: str) -> str:
    """Whitespace collapsed, so a question can never start a second line of a prompt."""
    return " ".join(text.split())


@dataclass(frozen=True)
class QuestionSpan:
    """A question sentence: its text (whitespace collapsed) and where it sits in the turn.

    `text[start:end]` of the turn it came from is the sentence as written.
    """

    text: str
    start: int
    end: int


def locate_questions(text: str) -> list[QuestionSpan]:
    """The sentences of `text` that end in a question mark, with their place in `text`.

    Sentences break after ".", "!" or "?" followed by a space, so "30.50 euros" stays whole.
    """
    spans: list[QuestionSpan] = []
    position = 0
    breaks = [(match.start(), match.end()) for match in _SENTENCE_BREAK.finditer(text)]
    for stop, resume in [*breaks, (len(text), len(text))]:
        piece = text[position:stop]
        start = position + len(piece) - len(piece.lstrip())
        end = position + len(piece.rstrip())
        if piece.rstrip(_CLOSERS).endswith("?"):
            spans.append(QuestionSpan(one_line(piece), start, end))
        position = resume
    return spans


def split_questions(text: str) -> list[str]:
    """The sentences of `text` that end in a question mark, whitespace collapsed."""
    return [span.text for span in locate_questions(text)]


def script_questions(script: str) -> list[str]:
    """The questions of a founder's script: sentences ending in "?", and numbered lines.

    List numbers and bullets are dropped ("1. Tell me..." is "Tell me..."). Anything else (a
    title, an intro line) is not a question.
    """
    questions: list[str] = []
    for line in script.splitlines():
        found = split_questions(_LIST_MARK.sub("", line, count=1))
        if found:
            questions.extend(found)
        elif _NUMBERED.match(line) and (text := one_line(_NUMBERED.sub("", line, count=1))):
            questions.append(text)
    return questions


def prefilter(questions: Sequence[str]) -> tuple[list[tuple[int, QuestionFlag]], list[int]]:
    """Split off the questions `HYPOTHETICAL_RE` flags: ((position, flag) pairs, other positions).

    A hypothetical needs no model, so it carries no rewrite.
    """
    flagged: list[tuple[int, QuestionFlag]] = []
    rest: list[int] = []
    for position, question in enumerate(questions):
        if HYPOTHETICAL_RE.search(question):
            flagged.append((position, QuestionFlag(question, "hypothetical")))
        else:
            rest.append(position)
    return flagged, rest


def classify_with_model(
    client: LlmClient,
    questions: Sequence[str],
    positions: Sequence[int],
    *,
    content: Literal["interview", "non_personal"],
    privacy_mode: str | None = None,
    interview_id: int | None = None,
) -> list[tuple[int, QuestionFlag]]:
    """The fast model's reading of `questions[p]` for each position, in batches of 20.

    A question with several flags gets one entry per flag; one with none gets kind "ok". A flag
    the app does not know is dropped, and a question the model skipped (or answered twice, or
    that has an index nobody asked about) gets no entry: nothing is guessed. Raises the client's
    errors.
    """
    results: list[tuple[int, QuestionFlag]] = []
    for start in range(0, len(positions), BATCH_SIZE):
        batch = positions[start : start + BATCH_SIZE]
        out = client.complete_json(
            "fast",
            "classify_questions",
            {"questions": "\n".join(f"[{p}] {one_line(questions[p])}" for p in batch)},
            ClassifyQuestionsOut,
            content=content,
            step="classify_questions",
            interview_id=interview_id,
            privacy_mode=privacy_mode,
        )
        assert isinstance(out, ClassifyQuestionsOut)
        pending = set(batch)
        for item in out.classifications:
            if item.idx not in pending:
                continue
            pending.discard(item.idx)  # the first answer for a question counts
            known = (_FLAG_KINDS.get(flag.strip().lower()) for flag in item.flags)
            kinds = list(dict.fromkeys(kind for kind in known if kind is not None))
            if item.flags and not kinds:
                continue  # only flags this app does not know: no reading to report
            text = questions[item.idx]
            if not kinds:
                results.append((item.idx, QuestionFlag(text, "ok")))
            rewrite = (item.rewrite or "").strip() or None
            results.extend((item.idx, QuestionFlag(text, kind, rewrite)) for kind in kinds)
    return results


def classify_questions(
    client: LlmClient,
    questions: Sequence[str],
    *,
    content: Literal["interview", "non_personal"] = "interview",
    privacy_mode: str | None = None,
    interview_id: int | None = None,
) -> list[QuestionFlag]:
    """Flags for `questions`, in their order (see `classify_with_model` for the entries).

    Questions `HYPOTHETICAL_RE` catches are flagged "hypothetical" without a model call. Raises
    the client's errors.
    """
    flagged, rest = prefilter(questions)
    modelled = classify_with_model(
        client, questions, rest,
        content=content, privacy_mode=privacy_mode, interview_id=interview_id,
    )  # fmt: skip
    pairs = sorted(flagged + modelled, key=lambda pair: pair[0])  # stable: a question's flags stay
    return [flag for _, flag in pairs]


def lint_script(
    client: LlmClient, script: str, *, privacy_mode: str | None = None
) -> list[QuestionFlag]:
    """Flags for the questions of the founder's script. The script is not interview content.

    Raises `ScriptTooLong` before any model call when it has too many questions.
    """
    questions = script_questions(script)
    if len(questions) > MAX_SCRIPT_QUESTIONS:
        raise ScriptTooLong(f"At most {MAX_SCRIPT_QUESTIONS} questions per script")
    return classify_questions(client, questions, content="non_personal", privacy_mode=privacy_mode)
