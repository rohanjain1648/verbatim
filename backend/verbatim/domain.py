"""Domain vocabulary shared by the pipeline, the verdict logic and the API."""

from dataclasses import dataclass
from enum import IntEnum, StrEnum


class Speaker(StrEnum):
    INTERVIEWER = "interviewer"
    INTERVIEWEE = "interviewee"
    UNKNOWN = "unknown"


class Stance(StrEnum):
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    NEUTRAL = "neutral"


class Level(IntEnum):
    L0 = 0
    L1 = 1
    L2 = 2
    L3 = 3
    L4 = 4
    L5 = 5


LEVEL_NAMES: dict[Level, str] = {
    Level.L5: "Commitment / money",
    Level.L4: "Specific past behaviour",
    Level.L3: "Current workaround",
    Level.L2: "Opinion",
    Level.L1: "Hypothetical",
    Level.L0: "Compliment",
}


class Verdict(StrEnum):
    SUPPORTED = "Supported"
    CONTRADICTED = "Contradicted"
    MIXED = "Mixed"
    NOT_ENOUGH = "Not enough evidence"


VERDICT_RANK: dict[Verdict, int] = {
    Verdict.CONTRADICTED: 0,
    Verdict.NOT_ENOUGH: 1,
    Verdict.MIXED: 2,
    Verdict.SUPPORTED: 3,
}


class Relationship(StrEnum):
    STRANGER = "stranger"
    WARM_INTRO = "warm_intro"
    FRIEND_FAMILY = "friend_family"


class CardStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    EDITED = "edited"


class HypothesisType(StrEnum):
    PROBLEM = "problem"
    CUSTOMER = "customer"
    SOLUTION = "solution"
    WTP = "wtp"


class CardKind(StrEnum):
    MONEY = "money"
    WORKAROUND = "workaround"
    BEHAVIOUR = "behaviour"
    EMOTION = "emotion"
    OPINION = "opinion"
    HYPOTHETICAL = "hypothetical"
    COMPLIMENT = "compliment"


@dataclass(frozen=True)
class ParsedTurn:
    idx: int
    speaker: Speaker
    raw_speaker: str | None
    start_s: float | None
    end_s: float | None
    text: str


@dataclass(frozen=True)
class InterviewMeta:
    id: int
    segment: str
    relationship: Relationship


@dataclass(frozen=True)
class CardView:
    id: int
    interview_id: int
    hypothesis_id: int | None
    stance: Stance
    level: Level
    status: CardStatus
    founder_hypothesis_id: int | None
    founder_stance: Stance | None
    founder_level: Level | None


@dataclass(frozen=True)
class RoundView:
    """One verdict round of a hypothesis, as the bias mirror reads it (from a `VerdictRound`)."""

    hypothesis_id: int
    hypothesis_code: str
    agent_verdict: Verdict
    with_edits_verdict: Verdict
    founder_final_verdict: Verdict | None
    final_confidence: int | None
