"""Fournil synthetic dataset and planted ground truth (Task 23, spec 8.1)."""

import re
from pathlib import Path

import yaml

from verbatim.config import Thresholds
from verbatim.domain import (
    CardStatus,
    CardView,
    InterviewMeta,
    Level,
    ParsedTurn,
    Relationship,
    Stance,
)
from verbatim.evidence.grounding import ground_quote
from verbatim.ingest.transcript_parsers import assign_roles, parse_transcript
from verbatim.judgment.bias_mirror import compute_bias_mirror
from verbatim.judgment.verdict import compute_verdict

FOURNIL = Path(__file__).resolve().parents[3] / "data" / "fournil"
PROJECT = yaml.safe_load((FOURNIL / "project.yaml").read_text(encoding="utf-8"))
GT = yaml.safe_load((FOURNIL / "ground_truth.yaml").read_text(encoding="utf-8"))
T = Thresholds()
HYP_IDS = {"H1": 1, "H2": 2, "H3": 3}

_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n(.*)\Z", re.DOTALL)


def _script_meta(interview_name: str) -> dict:
    raw = (FOURNIL / "scripts" / f"{interview_name}.md").read_text(encoding="utf-8")
    m = _FRONT_MATTER.match(raw.replace("\r\n", "\n"))
    assert m is not None
    return yaml.safe_load(m.group(1))


def turns_of(interview_name: str) -> list[ParsedTurn]:
    vtt = (FOURNIL / "transcripts" / f"{interview_name}.vtt").read_text(encoding="utf-8")
    turns, needs_check = assign_roles(parse_transcript(vtt, "vtt"), PROJECT["interviewer_name"])
    assert not needs_check, f"{interview_name} must have clean speaker roles"
    return turns


def all_ids(interview_name: str) -> list[int]:
    return [t.idx for t in turns_of(interview_name)]


def _int_num(interview_name: str) -> int:
    return int(interview_name.split("_")[1])


def gt_metas() -> dict[int, InterviewMeta]:
    metas: dict[int, InterviewMeta] = {}
    for idx in range(1, 9):
        name = f"interview_{idx:02d}"
        meta = _script_meta(name)
        metas[idx] = InterviewMeta(
            id=idx,
            segment=meta["segment"],
            relationship=Relationship(meta["relationship"]),
        )
    return metas


def gt_cardviews(code: str | None = None) -> list[CardView]:
    out: list[CardView] = []
    for idx, c in enumerate(GT["cards"], start=1):
        if code is not None and c["hypothesis"] != code:
            continue
        out.append(
            CardView(
                id=idx,
                interview_id=_int_num(c["interview"]),
                hypothesis_id=HYP_IDS[c["hypothesis"]],
                stance=Stance(c["stance"]),
                level=Level(c["level"]),
                status=CardStatus.PENDING,
                founder_hypothesis_id=None,
                founder_stance=None,
                founder_level=None,
            )
        )
    return out


def test_every_ground_truth_quote_is_verbatim():
    for c in GT["cards"]:
        turns = turns_of(c["interview"])
        assert ground_quote(c["quote"], turns, [t.idx for t in turns]).ok, c


def test_ground_truth_verdicts_follow_engine():
    metas = gt_metas()
    for code, expected in GT["verdicts"].items():
        facts = compute_verdict(gt_cardviews(code), metas, HYP_IDS[code], 3, T)
        assert facts.verdict.value == expected


def test_compliment_trap_shape():
    h2 = [c for c in GT["cards"] if c["hypothesis"] == "H2" and c["stance"] == "supports"]
    assert len(h2) == 6
    assert {c["level"] for c in h2} <= {0, 1}
    assert len({c["interview"] for c in h2}) == 3
    metas = gt_metas()
    supporters = {_int_num(c["interview"]) for c in h2}
    friends = {i for i in supporters if metas[i].relationship == Relationship.FRIEND_FAMILY}
    assert len(friends) == 2
    strong_h2 = [c for c in GT["cards"] if c["hypothesis"] == "H2" and c["level"] >= 3]
    assert len(strong_h2) <= 1


def test_bias_note_fires_on_h2():
    notes = compute_bias_mirror(
        gt_cardviews("H2"), gt_metas(), [], [], {}, T, code_by_id={2: "H2"}
    )
    assert any(n.kind == "friends_supporters" for n in notes)


def test_h1_and_h3_strong_interviewee_counts_and_coaching_planted():
    h1_strong = {
        c["interview"]
        for c in GT["cards"]
        if c["hypothesis"] == "H1" and c["stance"] == "supports" and c["level"] >= 4
    }
    h3_strong = {
        c["interview"]
        for c in GT["cards"]
        if c["hypothesis"] == "H3" and c["stance"] == "contradicts" and c["level"] >= 3
    }
    assert len(h1_strong) >= 3 and len(h3_strong) >= 3
    kinds = [n["kind"] for n in GT["coaching"]]
    assert kinds.count("leading") >= 3
    assert kinds.count("pitch") >= 2
    assert kinds.count("missed_followup") >= 2
    assert any(
        n["interview"] == "interview_03"
        and n["kind"] == "missed_followup"
        and "we bin about 40 euros of bread a day" in n["quote"].lower()
        for n in GT["coaching"]
    )
    # Interview 08 is in French and every script is 1,500-2,250 words.
    assert _script_meta("interview_08")["language"] == "fr"
    for idx in range(1, 9):
        words = len((FOURNIL / "scripts" / f"interview_{idx:02d}.md").read_text(encoding="utf-8").split())
        assert 1500 <= words <= 2250, (idx, words)
