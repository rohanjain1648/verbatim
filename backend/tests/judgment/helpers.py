"""Builders shared by the judgment tests (verdict engine, reveal, narrative, bias mirror).

`cv` builds one graded card, `metas` the project's interviews. Import as
`from judgment.helpers import H, T, cv, metas`.
"""

from itertools import count
from typing import Any

from verbatim.config import Thresholds
from verbatim.domain import CardStatus, CardView, InterviewMeta, Level, Relationship, Stance

H = 1  # the hypothesis the tests ask about
T = Thresholds()  # the default thresholds

DEFAULT_INTERVIEWS = 10  # a project big enough that "small_n" stays quiet unless asked for

_card_ids = count(1)


def cv(interview_id: int, stance: str | Stance, level: int | Level, **fields: Any) -> CardView:
    """A pending card of `interview_id` on hypothesis `H`, graded `stance` / `level`.

    Ids count up from 1 across the test run; any other `CardView` field, `id` included, can be
    given as a keyword (`status=CardStatus.REJECTED`, `founder_stance=Stance.SUPPORTS`, ...).
    """
    values: dict[str, Any] = {
        "hypothesis_id": H,
        "status": CardStatus.PENDING,
        "founder_hypothesis_id": None,
        "founder_stance": None,
        "founder_level": None,
    }
    if "id" not in fields:
        values["id"] = next(_card_ids)
    values.update(fields)
    return CardView(interview_id=interview_id, stance=Stance(stance), level=Level(level), **values)


def metas(
    friends: set[int] | frozenset[int] = frozenset(),
    n: int | None = None,
    segments: dict[int, str] | None = None,
) -> dict[int, InterviewMeta]:
    """The interviews 1..`n` (default 10), keyed by id.

    Those in `friends` are friend_family, the rest strangers. Each interview has a segment of its
    own ("segment-<id>") unless `segments` maps its id to one, so no segment dominates by accident.
    """
    total = DEFAULT_INTERVIEWS if n is None else n
    outside = sorted(i for i in friends if not 1 <= i <= total)
    if outside:
        raise ValueError(f"friends {outside} are not among the {total} interviews")
    given = segments or {}
    return {
        i: InterviewMeta(
            id=i,
            segment=given.get(i, f"segment-{i}"),
            relationship=Relationship.FRIEND_FAMILY if i in friends else Relationship.STRANGER,
        )
        for i in range(1, total + 1)
    }
