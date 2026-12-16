"""Narrative and Steelman the No (spec 5.3): a model writes prose around facts code computed.

Every number in the prose is checked against `allowed_numbers(facts)` plus the numbers inside
the cited cards' own quotes. A reply that states another number is regenerated once (with the
offending numbers named), then replaced by a template built from the facts alone. The prompts
are never given the founder's blind call, confidence or edits.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass

from verbatim.domain import LEVEL_NAMES, Level, Stance, Verdict
from verbatim.evidence.extract import HypothesisBrief
from verbatim.judgment.verdict import VerdictFacts, _number, allowed_numbers
from verbatim.llm.client import LlmError
from verbatim.llm.schemas import NarrativeOut, SteelmanOut

NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?%?")
_CITATION_RE = re.compile(r"\[C\d+\]")


@dataclass(frozen=True)
class PromptCard:
    """A counted card as a prompt sees it (pseudonymised text only)."""

    id: int
    pseudonym: str
    segment: str
    relationship: str
    level: Level
    stance: Stance
    quote: str


@dataclass(frozen=True)
class Steelman:
    text: str
    cited_card_ids: list[int]


def _numbers_in(text: str) -> list[str]:
    return [m.replace(",", ".") for m in NUMBER_RE.findall(_CITATION_RE.sub("", text))]


def check_numbers(text: str, allowed: set[str]) -> bool:
    """True when every number in `text` (citations like [C12] excluded) is in `allowed`."""
    return all(n in allowed for n in _numbers_in(text))


def _bad_numbers(text: str, allowed: set[str]) -> list[str]:
    return sorted({n for n in _numbers_in(text) if n not in allowed})


def _quote_numbers(cards: Mapping[int, PromptCard]) -> set[str]:
    return {n.replace(",", ".") for c in cards.values() for n in NUMBER_RE.findall(c.quote)}


def _facts_text(facts: VerdictFacts, k: int) -> str:
    excluded = facts.excluded_by_founder
    lines = [
        f"strong supporting interviewees: {facts.n_strong_pos}",
        f"strong contradicting interviewees: {facts.n_strong_neg}",
        f"support weight: {_number(facts.S)}",
        f"contradiction weight: {_number(facts.C)}",
        f"interviews in the project: {facts.n_interviews_total}",
        f"cards counted: {facts.n_counted_cards}",
        f"threshold k (strong supporters needed): {k}",
        (f"cards the founder excluded: {sum(excluded.values())} "
        f"({excluded.get('supports', 0)} supporting, {excluded.get('contradicts', 0)} contradicting)"),
        f"warnings: {', '.join(facts.warnings) or 'none'}",
    ]
    return "\n".join(lines)


def _cards_text(cards: Mapping[int, PromptCard], order: list[int]) -> str:
    rows = []
    for cid in order:
        c = cards.get(cid)
        if c is not None:
            rows.append(
                f"[C{c.id}] {c.pseudonym} | {c.segment} | {c.relationship} | "
                f"{LEVEL_NAMES[c.level]} | {c.stance.value} | {c.quote}"
            )
    return "\n".join(rows)


def _hypothesis_text(brief: HypothesisBrief, k: int) -> str:
    return f"{brief.code}: {brief.statement} (falsified if fewer than {k} strong supporters)"


def template_narrative(facts: VerdictFacts) -> str:
    """The narrative without a model: the verdict and the computed counts, nothing else."""
    parts = [
        (f"{facts.verdict.value}: {facts.n_strong_pos} interviewee(s) gave strong support and "
        f"{facts.n_strong_neg} gave strong contradicting evidence, across "
        f"{facts.n_interviews_total} interview(s); support weighs {_number(facts.S)} "
        f"against {_number(facts.C)}.")
    ]
    if facts.verdict == Verdict.NOT_ENOUGH:
        parts.append("There is not yet enough strong evidence either way.")
    if facts.warnings:
        parts.append("Warnings: " + ", ".join(w.replace("_", " ") for w in facts.warnings) + ".")
    return " ".join(parts)


def template_steelman(facts: VerdictFacts, k: int) -> str:
    """Steelman the No from the facts alone."""
    if facts.n_strong_neg:
        lead = (
            f"{facts.n_strong_neg} interviewee(s) gave strong evidence against this hypothesis; "
            f"contradicting evidence weighs {_number(facts.C)} against support of "
            f"{_number(facts.S)}."
        )
    else:
        lead = (
            f"No interviewee gave strong contradicting evidence, but only {facts.n_strong_pos} "
            f"gave strong support where {k} are needed."
        )
    weak = [w.replace("_", " ") for w in facts.warnings]
    tail = f" Weaknesses to answer: {', '.join(weak)}." if weak else ""
    return lead + tail


def _regenerating(client, prompt_id: str, base: dict, schema, step, attempt_ok, privacy_mode):
    """Call twice at most; the second call names the numbers the first one got wrong."""
    variables = dict(base)
    for attempt in (1, 2):
        try:
            out = client.complete_json(
                "strong", prompt_id, variables, schema, "interview",
                step=step, privacy_mode=privacy_mode,
            )
        except LlmError:
            return None
        bad = attempt_ok(out)
        if not bad:
            return out
        variables = {
            **base,
            "facts": base["facts"]
            + f"\nCORRECTION: your previous answer stated numbers not in FACTS ({', '.join(bad)}). "
            "Use only the numbers in FACTS.",
        }
    return None


def write_narrative(
    client,
    facts: VerdictFacts,
    cards_by_id: Mapping[int, PromptCard],
    hypothesis_brief: HypothesisBrief,
    k: int = 3,
    *,
    privacy_mode: str | None = None,
) -> str:
    """The explanation of `facts.verdict`, checked; the template when the model cannot be."""
    allowed = allowed_numbers(facts, k) | _quote_numbers(cards_by_id)
    base = {
        "hypothesis": _hypothesis_text(hypothesis_brief, k),
        "verdict": facts.verdict.value,
        "facts": _facts_text(facts, k),
        "cards": _cards_text(cards_by_id, facts.cited_card_ids),
    }

    def bad(out: NarrativeOut) -> list[str]:
        return _bad_numbers(out.narrative, allowed)

    out = _regenerating(
        client, "verdict_narrative", base, NarrativeOut, "narrative", bad, privacy_mode
    )
    return out.narrative.strip() if out is not None else template_narrative(facts)


def write_steelman(
    client,
    facts: VerdictFacts,
    cards_by_id: Mapping[int, PromptCard],
    hypothesis_brief: HypothesisBrief,
    k: int = 3,
    *,
    privacy_mode: str | None = None,
) -> Steelman:
    """Steelman the No, citing only the hypothesis's counted cards (`cards_by_id`)."""
    allowed = allowed_numbers(facts, k) | _quote_numbers(cards_by_id)
    base = {
        "hypothesis": _hypothesis_text(hypothesis_brief, k),
        "facts": _facts_text(facts, k),
        "cards": _cards_text(cards_by_id, facts.cited_card_ids),
    }
    out = None
    if cards_by_id:
        out = _regenerating(
            client, "steelman", base, SteelmanOut, "steelman",
            lambda o: _bad_numbers(o.text, allowed), privacy_mode,
        )
    if out is None:
        # The template argues from the counts; it cites the contradicting cards behind them.
        against = [
            cid for cid in facts.cited_card_ids
            if cid in cards_by_id and cards_by_id[cid].stance == Stance.CONTRADICTS
        ]  # fmt: skip
        return Steelman(template_steelman(facts, k), against)
    cited = [c for c in dict.fromkeys(out.cited_cards) if c in cards_by_id]
    return Steelman(out.text.strip(), cited)
