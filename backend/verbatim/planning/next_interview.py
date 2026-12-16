"""Planning the next interviews (spec 4 step 11, 7.1): evidence gaps -> a linted script.

`gaps` is pure code over the computed verdicts and the interviews' segments. `next_interview_plan`
sends only those gaps (never interview text, and never the founder's pitch or confidence) with
`content="non_personal"`, then passes every generated question through the question linter so a
hypothetical or leading question cannot slip into the script.
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from verbatim.coaching.questions import HYPOTHETICAL_RE, classify_questions
from verbatim.domain import InterviewMeta, Relationship, Verdict
from verbatim.evidence.extract import HypothesisBrief
from verbatim.judgment.verdict import VerdictFacts
from verbatim.llm.schemas import NextInterviewOut


@dataclass(frozen=True)
class Gaps:
    thin_hypotheses: list[str]
    missing_segments: list[str]
    counts: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Plan:
    who: list[str]
    questions: list[str]
    rationale: str


def gaps(
    facts_by_hypothesis: Mapping[str, VerdictFacts],
    interviews: Mapping[int, InterviewMeta],
    project_segments: Sequence[str] = (),
) -> Gaps:
    """Which hypotheses are thin and which segments have not been heard from yet."""
    thin = [
        code
        for code, facts in sorted(
            facts_by_hypothesis.items(),
            key=lambda kv: (kv[1].n_strong_pos + kv[1].n_strong_neg, kv[0]),
        )
        if facts.verdict in (Verdict.NOT_ENOUGH, Verdict.MIXED)
    ]
    by_segment = Counter(m.segment for m in interviews.values())
    by_rel = Counter(m.relationship.value for m in interviews.values())
    missing = [s for s in project_segments if by_segment[s] == 0]
    counts = {
        "hypotheses": {
            code: {
                "verdict": f.verdict.value,
                "n_strong_pos": f.n_strong_pos,
                "n_strong_neg": f.n_strong_neg,
                "S": f.S,
                "C": f.C,
                "warnings": list(f.warnings),
            }
            for code, f in facts_by_hypothesis.items()
        },
        "segments": dict(by_segment),
        "relationships": dict(by_rel),
        "n_interviews": len(interviews),
        "n_strangers": sum(
            1 for m in interviews.values() if m.relationship == Relationship.STRANGER
        ),
    }
    return Gaps(thin_hypotheses=thin, missing_segments=missing, counts=counts)


def _format_gaps(g: Gaps, hypotheses: Sequence[HypothesisBrief]) -> str:
    statements = {h.code: h.statement for h in hypotheses}
    lines = [f"Thin hypotheses (thinnest first): {', '.join(g.thin_hypotheses) or 'none'}"]
    lines.append(f"Missing segments: {', '.join(g.missing_segments) or 'none'}")
    lines.append(f"Interviews so far: {g.counts.get('n_interviews', 0)}")
    for code, info in (g.counts.get("hypotheses") or {}).items():
        stmt = statements.get(code, "")
        lines.append(
            f"{code} ({stmt}): {info['verdict']} | strong supporters {info['n_strong_pos']} | "
            f"strong contradictors {info['n_strong_neg']} | warnings {', '.join(info['warnings']) or 'none'}"
        )
    return "\n".join(lines)


def _fallback_question(code: str | None) -> str:
    target = f"for {code}" if code else "in your work"
    return f"Walk me through the last time this came up {target} — what happened and what did it cost?"


def _clean_questions(
    client, raw: list[tuple[str, str | None]], privacy_mode: str | None
) -> list[str]:
    if not raw:
        return []
    texts = [q for q, _ in raw]
    flags = classify_questions(client, texts, content="non_personal", privacy_mode=privacy_mode)
    by_text: dict[str, list] = {}
    for flag in flags:
        by_text.setdefault(flag.text, []).append(flag)
    cleaned = []
    for text, code in raw:
        bad = [f for f in by_text.get(text, []) if f.kind != "ok"]
        if not bad and not HYPOTHETICAL_RE.search(text):
            cleaned.append(text)
            continue
        rewrite = next((f.rewrite for f in bad if f.rewrite and not HYPOTHETICAL_RE.search(f.rewrite)), None)
        cleaned.append(rewrite or _fallback_question(code))
    return cleaned


def next_interview_plan(
    client,
    g: Gaps,
    hypotheses: Sequence[HypothesisBrief],
    *,
    language: str = "en",
    privacy_mode: str | None = None,
) -> Plan:
    """Ask the strong model for the next-interview plan, then lint its questions."""
    out = client.complete_json(
        "strong",
        "next_interview",
        {"gaps": _format_gaps(g, hypotheses), "language": language},
        NextInterviewOut,
        content="non_personal",
        step="next_interview",
        privacy_mode=privacy_mode,
    )
    assert isinstance(out, NextInterviewOut)
    who = [
        f"{w.profile} ({w.segment}): {w.why}".strip() if w.segment else f"{w.profile}: {w.why}".strip()
        for w in out.who_next
    ]
    raw = [(item.question, item.hypothesis) for item in out.script if item.question.strip()]
    questions = _clean_questions(client, raw, privacy_mode)
    rationale = " ".join(f"{p.hypothesis}: {p.why}".strip(": ") for p in out.priorities).strip()
    return Plan(who=who, questions=questions, rationale=rationale)
