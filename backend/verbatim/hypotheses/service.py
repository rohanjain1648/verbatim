"""Hypothesis pre-registration (spec 4 step 2): create, edit, lock, and count goalpost moves.

A founder writes up to seven hypotheses before any analysis. The first interview to reach
`done` locks them (`lock_project_hypotheses`, the first post-process hook); from then on an edit
is still saved, but it bumps `version` and keeps the previous values in `history`, so a moved
goalpost is visible instead of silent. Before the lock, edits just overwrite. A hypothesis added
once the project is locked is created locked, and its history says so: it was not pre-registered.

These functions never commit: the caller (a route, or the post-process hook runner) does.
"""

from typing import Any

from sqlmodel import Session, col, select

from verbatim.domain import HypothesisType
from verbatim.models import Hypothesis, Interview, utcnow
from verbatim.pipeline import interview_graph

MAX_HYPOTHESES = 7
K_THRESHOLD_RANGE = (1, 10)
PRIOR_CONFIDENCE_RANGE = (0, 100)
TYPES = tuple(t.value for t in HypothesisType)

# What `history` keeps of a version that an edit replaces.
HISTORY_FIELDS = ("statement", "k_threshold", "falsify_text", "type", "prior_confidence")
ADDED_AFTER_LOCK = "added_after_lock"  # the `event` of the history entry of a late hypothesis


class HypothesisError(ValueError):
    """The request cannot be accepted as written; the message is the 422 detail."""


def _in_range(value: int, bounds: tuple[int, int]) -> bool:
    return bounds[0] <= value <= bounds[1]


def clean_fields(values: dict[str, Any]) -> dict[str, Any]:
    """The given hypothesis fields, trimmed and validated (only the keys that are present)."""
    fields = dict(values)
    for name in ("statement", "falsify_text"):
        if name in fields:
            fields[name] = fields[name].strip()
    if "statement" in fields and not fields["statement"]:
        raise HypothesisError("Statement is required")
    if "type" in fields and fields["type"] not in TYPES:
        raise HypothesisError(f"Type must be one of: {', '.join(TYPES)}")
    if "k_threshold" in fields and not _in_range(fields["k_threshold"], K_THRESHOLD_RANGE):
        raise HypothesisError("k_threshold must be between 1 and 10")
    if "prior_confidence" in fields and not _in_range(
        fields["prior_confidence"], PRIOR_CONFIDENCE_RANGE
    ):
        raise HypothesisError("prior_confidence must be between 0 and 100")
    return fields


def project_hypotheses(session: Session, project_id: int) -> list[Hypothesis]:
    """The project's hypotheses in code order (H1, H2, ...: the order they were created)."""
    query = select(Hypothesis).where(Hypothesis.project_id == project_id)
    return list(session.exec(query.order_by(col(Hypothesis.id))).all())


def add_hypothesis(session: Session, project_id: int, values: dict[str, Any]) -> Hypothesis:
    """Add the next hypothesis (code H<n>) to a project; at most seven.

    Once any hypothesis of the project is locked, a new one is created locked too (version 1,
    history `[{event: "added_after_lock", at}]`): it was written after analysis began, so it
    must not look pre-registered.
    """
    fields = clean_fields(values)
    existing = project_hypotheses(session, project_id)
    if len(existing) >= MAX_HYPOTHESES:
        raise HypothesisError(f"At most {MAX_HYPOTHESES} hypotheses")
    hypothesis = Hypothesis(project_id=project_id, code=f"H{len(existing) + 1}", **fields)
    if any(h.locked_at is not None for h in existing):
        now = utcnow()
        hypothesis.locked_at = now
        hypothesis.history = [{"event": ADDED_AFTER_LOCK, "at": now.isoformat()}]
    session.add(hypothesis)
    return hypothesis


def edit_hypothesis(
    session: Session, hypothesis: Hypothesis, changes: dict[str, Any]
) -> Hypothesis:
    """Apply the founder's changes. After the lock, a real change is a new version.

    The version bump keeps the replaced version's values in `history`. A change that sets
    every field to what it already is does nothing, so it is never a false goalpost move.
    """
    changed = {
        name: value
        for name, value in clean_fields(changes).items()
        if getattr(hypothesis, name) != value
    }
    if not changed:
        return hypothesis
    if hypothesis.locked_at is not None:
        replaced = {
            "version": hypothesis.version,
            **{name: getattr(hypothesis, name) for name in HISTORY_FIELDS},
            "at": utcnow().isoformat(),
        }
        # A new list, not an append: a JSON column does not notice in-place changes.
        hypothesis.history = [*hypothesis.history, replaced]
        hypothesis.version += 1
    for name, value in changed.items():
        setattr(hypothesis, name, value)
    session.add(hypothesis)
    return hypothesis


def lock_project_hypotheses(session: Session, interview_id: int) -> None:
    """Lock every unlocked hypothesis of the interview's project (the pre-registration point).

    Registered first in the post-process hooks, so the first interview to reach `done` locks the
    project. A hypothesis that is already locked keeps its first lock time, which makes the hook
    safe to run again on a retry.
    """
    interview = session.get(Interview, interview_id)
    if interview is None:
        return
    now = utcnow()
    unlocked = session.exec(
        select(Hypothesis).where(
            Hypothesis.project_id == interview.project_id, col(Hypothesis.locked_at).is_(None)
        )
    ).all()
    for hypothesis in unlocked:
        hypothesis.locked_at = now
        session.add(hypothesis)


def goalpost_moves(session: Session, project_id: int) -> list[dict[str, Any]]:
    """Hypotheses that moved after the lock, in code order: `{code, versions_after_lock}`.

    Only an edit after the lock raises `version`, so `version - 1` counts those edits. A
    hypothesis added after the lock is listed too, with `added_after_lock: true` (and 0 versions
    if it was never edited). The key is absent for one that was pre-registered.
    """
    moves: list[dict[str, Any]] = []
    for h in project_hypotheses(session, project_id):
        added = any(entry.get("event") == ADDED_AFTER_LOCK for entry in h.history)
        if h.version > 1 or added:
            move: dict[str, Any] = {"code": h.code, "versions_after_lock": h.version - 1}
            if added:
                move["added_after_lock"] = True
            moves.append(move)
    return moves


# First, so the project locks before any later hook runs.
interview_graph.register_post_process_hook(lock_project_hypotheses, first=True)
