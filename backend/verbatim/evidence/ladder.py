"""Strength ladder: maps an evidence level (L0..L5) to its configured weight."""

from verbatim.config import Thresholds
from verbatim.domain import Level


def weight(level: Level, t: Thresholds) -> float:
    """Return the weight of `level` from the configured thresholds."""
    return t.level_weights[int(level)]
