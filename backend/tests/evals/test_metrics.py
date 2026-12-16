"""Unit tests for evals/metrics.py (Task 25)."""

import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals.metrics import (
    coaching_recall,
    extraction_scores,
    level_scores,
    match_cards,
    stance_accuracy,
    verdict_accuracy,
)


@dataclass
class _Card:
    interview_id: int
    char_start: int
    char_end: int
    level: int = 3
    stance: str = "supports"
    quote: str = ""


def pc(interview_id: int, start: int, end: int, level: int = 3, stance: str = "supports") -> _Card:
    return _Card(interview_id, start, end, level, stance)


def tc(interview_id: int, start: int, end: int, level: int = 3, stance: str = "supports") -> _Card:
    return _Card(interview_id, start, end, level, stance)


def pl(level: int) -> _Card:
    return _Card(1, 0, 10, level=level)


def tl(level: int) -> _Card:
    return _Card(1, 0, 10, level=level)


def test_span_overlap_matching():
    pairs = match_cards([pc(1, 10, 30)], [tc(1, 12, 32)])
    assert len(pairs) == 1


def test_precision_recall():
    assert extraction_scores(pairs=[1, 2], n_pred=4, n_truth=2) == {
        "precision": 0.5,
        "recall": 1.0,
    }


def test_within_one():
    assert level_scores([(pl(3), tl(4)), (pl(1), tl(4))]) == {
        "exact": 0.0,
        "within_one": 0.5,
    }


def test_stance_verdict_and_coaching_metrics():
    pairs = [(pc(1, 0, 10, stance="supports"), tc(1, 0, 10, stance="supports")),
             (pc(1, 20, 30, stance="neutral"), tc(1, 20, 30, stance="contradicts"))]
    assert stance_accuracy(pairs) == 0.5
    assert verdict_accuracy({"H1": "Supported", "H2": "Not enough evidence"},
                            {"H1": "Supported", "H2": "Not enough evidence"}) == 1.0
    assert coaching_recall(
        [{"interview": "interview_03", "kind": "missed_followup", "quote": "We bin about 40 euros of bread a day"}],
        [{"interview": "interview_03", "kind": "missed_followup", "quote": "We bin about 40 euros of bread a day"}],
    ) == 1.0
