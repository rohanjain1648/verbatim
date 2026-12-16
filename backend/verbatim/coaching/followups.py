"""Missed follow-ups (spec 7.1 step 7): did the interviewer move on from something worth probing?

A cheap pattern filter picks the candidates: interviewee turns that mention money, time, a
workaround or a strong feeling and are answered by an interviewer turn. Only those pairs go to
the model, which judges whether the interviewer probed. A note quotes the interviewee, and the
quote is checked against the transcript: the model's wording is never stored.
"""

import itertools
import re

from verbatim.coaching.questions import one_line
from verbatim.domain import ParsedTurn, Speaker
from verbatim.evidence.grounding import ground_quote
from verbatim.llm.client import LlmClient
from verbatim.llm.schemas import FollowupCheckOut
from verbatim.models import CoachingNote

BATCH_SIZE = 10  # candidate pairs per model call
DEFAULT_TIP = "Ask for the detail (how much, how often, what happened) before moving on."

_PERIOD = r"(?:day|week|month|year|jour|semaine|mois|an|année)s?"
_DURATION = (
    r"(?:seconds?|minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?"
    r"|secondes?|heures?|jours?|semaines?|mois|ans?|années?)"
)

# Money (currency symbols and words), time spent ("2 hours", "2h", "15 minutes") and quantity
# per period ("40 baguettes a day", "3 fois par semaine", "40/day"), in English and French.
MONEY_TIME_RE = re.compile(
    r"[€$£]"
    r"|\b(?:euros?|eur|usd|gbp|dollars?|pounds?|bucks|cents?|centimes?)\b"
    rf"|\b\d+(?:[.,]\d+)?\s*(?:{_DURATION}|h|min)\b"
    rf"|\b\d+(?:[.,]\d+)?\s+(?:\w+\s+){{0,2}}(?:a|an|per|par|every|each|chaque)\s*{_PERIOD}\b"
    rf"|\b\d+(?:[.,]\d+)?\s*/\s*{_PERIOD}\b",
    re.IGNORECASE,
)
WORKAROUND_RE = re.compile(
    r"\b(?:excel|spreadsheets?|google sheets?|tableur|feuille de calcul|by hand|manually"
    r"|manuellement|notebook|cahier|carnet|post-?its?|à la main|a la main)\b",
    re.IGNORECASE,
)
# Stems that start a word, and "hate" as a whole word ("whatever" contains "hate").
EMOTION_RE = re.compile(
    r"\b(?:frustr|annoy|stress|nightmare|cauchemar|[eé]nerv|agac|d[ée]test|p[ée]nible"
    r"|ras[- ]le[- ]bol|gal[eè]re(?:s|nt)?\b|hat(?:e|es|ed|ing)\b)",
    re.IGNORECASE,
)
_PATTERNS = (MONEY_TIME_RE, WORKAROUND_RE, EMOTION_RE)


def candidate_followups(turns: list[ParsedTurn]) -> list[int]:
    """The `idx` of each interviewee turn worth probing that an interviewer turn answers next.

    A turn qualifies when it matches the money/time, workaround or emotion pattern. "Next" is
    the following turn in transcript order: a candidate at the end, or followed by another
    interviewee (or unknown) turn, was not passed over by the interviewer.
    """
    ordered = sorted(turns, key=lambda t: t.idx)
    return [
        turn.idx
        for turn, following in itertools.pairwise(ordered)
        if turn.speaker == Speaker.INTERVIEWEE
        and following.speaker == Speaker.INTERVIEWER
        and any(pattern.search(turn.text) for pattern in _PATTERNS)
    ]


def _block(turn: ParsedTurn, following: ParsedTurn) -> str:
    # One line each, so a turn can never forge a "[candidate N]" header of its own.
    return (
        f"[candidate {turn.idx}]\n"
        f"INTERVIEWEE: {one_line(turn.text)}\n"
        f"NEXT INTERVIEWER TURN: {one_line(following.text)}"
    )


def check_followups(
    client: LlmClient,
    turns: list[ParsedTurn],
    candidates: list[int],
    *,
    privacy_mode: str | None = None,
    interview_id: int | None = None,
    fuzzy_min: int = 90,
) -> list[CoachingNote]:
    """Notes (unsaved drafts, `interview_id` unset) for the candidates the model says were missed.

    Each note cites `[interviewee idx, next interviewer idx]` and quotes the interviewee. The
    model's quote must be found in the interviewee's turn; the note stores the transcript's own
    wording of it, and a note whose quote cannot be found is dropped. A reply about a turn that
    was not asked about is ignored. Raises the client's errors; the caller decides what a failure
    costs.
    """
    ordered = sorted(turns, key=lambda t: t.idx)
    by_idx = {t.idx: t for t in ordered}
    following = {a.idx: b for a, b in itertools.pairwise(ordered)}
    pairs = [
        (by_idx[i], following[i])
        for i in dict.fromkeys(candidates)
        if i in by_idx and i in following and following[i].speaker == Speaker.INTERVIEWER
    ]
    drafts: list[CoachingNote] = []
    for start in range(0, len(pairs), BATCH_SIZE):
        batch = pairs[start : start + BATCH_SIZE]
        out = client.complete_json(
            "fast",
            "followup_check",
            {"candidates": "\n\n".join(_block(turn, nxt) for turn, nxt in batch)},
            FollowupCheckOut,
            content="interview",
            step="followup_check",
            interview_id=interview_id,
            privacy_mode=privacy_mode,
        )
        assert isinstance(out, FollowupCheckOut)
        asked = {turn.idx: (turn, nxt) for turn, nxt in batch}
        for check in out.checks:
            pair = asked.pop(check.turn_idx, None)  # the first answer for a candidate counts
            if pair is None or not check.missed:
                continue
            turn, nxt = pair
            grounded = ground_quote(check.quote, [turn], [turn.idx], fuzzy_min)
            if not grounded.ok or not grounded.matched_text:
                continue
            suggestion = (check.suggested_followup or "").strip() or check.why.strip()
            drafts.append(
                CoachingNote(
                    kind="missed_followup",
                    turn_ids=[turn.idx, nxt.idx],
                    quote=grounded.matched_text,
                    suggestion=suggestion or DEFAULT_TIP,
                )
            )
    return drafts
