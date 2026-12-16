"""Evaluation metrics for Verbatim (Task 25, spec 8.2).

Every metric is pure code over predicted and ground-truth items:
- `match_cards(predicted, truth, min_overlap=0.5)`: greedy character-span overlap within an interview.
- `extraction_scores(pairs, n_pred, n_truth)` -> `{"precision", "recall"}`.
- `level_scores(pairs)` -> `{"exact", "within_one"}`.
- `stance_accuracy(pairs)`, `verdict_accuracy(pred, truth)`, `coaching_recall(pred_notes, truth_notes)`.
"""

from collections.abc import Mapping, Sequence
from typing import Any


def _attr(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _span(card: Any) -> tuple[Any, int, int]:
    interview = _attr(card, "interview_id", _attr(card, "interview"))
    char_span = _attr(card, "char_span")
    if char_span and len(char_span) == 2:
        start, end = int(char_span[0]), int(char_span[1])
    else:
        start = int(_attr(card, "char_start", _attr(card, "start", 0)))
        end = int(_attr(card, "char_end", _attr(card, "end", 0)))
    return interview, start, end


def _overlap_ratio(a_start: int, a_end: int, b_start: int, b_end: int) -> float:
    inter = max(0, min(a_end, b_end) - max(a_start, b_start))
    if inter <= 0:
        return 0.0
    denom = max(1, min(a_end - a_start, b_end - b_start))
    return inter / denom


def match_cards(
    predicted: Sequence[Any], truth: Sequence[Any], min_overlap: float = 0.5
) -> list[tuple[Any, Any]]:
    """Greedy matching by character-span overlap ratio within the same interview."""
    candidates: list[tuple[float, int, int]] = []
    for p_idx, pred in enumerate(predicted):
        p_iv, p_s, p_e = _span(pred)
        p_q = str(_attr(pred, "quote", "")).strip().lower()
        for t_idx, tr in enumerate(truth):
            t_iv, t_s, t_e = _span(tr)
            if p_iv != t_iv:
                continue
            ratio = _overlap_ratio(p_s, p_e, t_s, t_e)
            if ratio == 0.0 and p_q:
                t_q = str(_attr(tr, "quote", "")).strip().lower()
                if t_q and (p_q in t_q or t_q in p_q):
                    ratio = min(len(p_q), len(t_q)) / max(len(p_q), len(t_q))
            if ratio >= min_overlap:
                candidates.append((ratio, p_idx, t_idx))
    candidates.sort(key=lambda item: (-item[0], item[1], item[2]))
    used_p: set[int] = set()
    used_t: set[int] = set()
    pairs: list[tuple[Any, Any]] = []
    for _, p_idx, t_idx in candidates:
        if p_idx in used_p or t_idx in used_t:
            continue
        used_p.add(p_idx)
        used_t.add(t_idx)
        pairs.append((predicted[p_idx], truth[t_idx]))
    return pairs


def extraction_scores(
    pairs: Sequence[Any], n_pred: int, n_truth: int
) -> dict[str, float]:
    matched = len(pairs)
    precision = matched / n_pred if n_pred > 0 else 0.0
    recall = matched / n_truth if n_truth > 0 else 0.0
    return {"precision": round(precision, 4), "recall": round(recall, 4)}


def level_scores(pairs: Sequence[tuple[Any, Any]]) -> dict[str, float]:
    if not pairs:
        return {"exact": 0.0, "within_one": 0.0}
    exact = 0
    within_one = 0
    for pred, tr in pairs:
        p_lvl = int(_attr(pred, "level", 0))
        t_lvl = int(_attr(tr, "level", 0))
        diff = abs(p_lvl - t_lvl)
        if diff == 0:
            exact += 1
        if diff <= 1:
            within_one += 1
    n = len(pairs)
    return {"exact": round(exact / n, 4), "within_one": round(within_one / n, 4)}


def stance_accuracy(pairs: Sequence[tuple[Any, Any]]) -> float:
    if not pairs:
        return 0.0
    hits = sum(
        1
        for pred, tr in pairs
        if str(_attr(pred, "stance", "")).lower() == str(_attr(tr, "stance", "")).lower()
    )
    return round(hits / len(pairs), 4)


def verdict_accuracy(pred: Mapping[str, Any], truth: Mapping[str, Any]) -> float:
    if not truth:
        return 0.0
    hits = sum(1 for k, v in truth.items() if str(pred.get(k)) == str(v))
    return round(hits / len(truth), 4)


def coaching_recall(
    pred_notes: Sequence[Any], truth_notes: Sequence[Any]
) -> float:
    if not truth_notes:
        return 0.0
    matched = 0
    for tr in truth_notes:
        t_iv = _attr(tr, "interview", _attr(tr, "interview_id"))
        t_kind = str(_attr(tr, "kind", "")).lower()
        t_quote = str(_attr(tr, "quote", "")).strip().lower()
        for pr in pred_notes:
            p_iv = _attr(pr, "interview", _attr(pr, "interview_id"))
            p_kind = str(_attr(pr, "kind", "")).lower()
            p_quote = str(_attr(pr, "quote", "")).strip().lower()
            if p_iv == t_iv and p_kind == t_kind and (
                not t_quote or t_quote in p_quote or p_quote in t_quote
            ):
                matched += 1
                break
    return round(matched / len(truth_notes), 4)
