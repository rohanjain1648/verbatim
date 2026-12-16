"""SQLModel tables (spec section 7.4).

Enum-valued columns are stored as their plain string/int values; the enums in
`verbatim.domain` are the vocabulary, not the column types.
"""

from datetime import UTC, datetime
from datetime import date as date_type
from typing import Any

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC)


class Project(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str
    idea: str
    segments: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    privacy_mode: str = "standard"
    interviewer_name: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class Hypothesis(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    code: str
    statement: str
    type: str
    k_threshold: int = 3
    falsify_text: str = ""
    prior_confidence: int = 50
    locked_at: datetime | None = None
    version: int = 1
    history: list[Any] = Field(default_factory=list, sa_column=Column(JSON))
    new_evidence: bool = False


class Interview(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    pseudonym: str
    segment: str
    relationship: str = "stranger"
    date: date_type | None = None
    language: str = "en"
    consent_at: datetime | None = None
    source_type: str
    status: str = "new"
    content_hash: str = ""
    audio_deleted_at: datetime | None = None
    error: str | None = None


class Turn(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    interview_id: int = Field(foreign_key="interview.id", index=True)
    idx: int
    speaker: str
    start_s: float | None = None
    end_s: float | None = None
    text_pseudo: str


class PiiMap(SQLModel, table=True):
    """Placeholder -> original mapping. Local only: never sent to models or exported."""

    id: int | None = Field(default=None, primary_key=True)
    interview_id: int = Field(foreign_key="interview.id", index=True)
    placeholder: str
    original: str


class EvidenceCard(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    interview_id: int = Field(foreign_key="interview.id", index=True)
    turn_ids: list[int] = Field(default_factory=list, sa_column=Column(JSON))
    quote: str
    char_span: list[int] = Field(default_factory=list, sa_column=Column(JSON))
    hypothesis_id: int | None = Field(default=None, foreign_key="hypothesis.id", index=True)
    stance: str
    level: int
    kinds: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    rationale: str = ""
    confidence: float = 0.0
    model: str = ""
    prompt_version: str = ""
    second_opinion: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON))
    founder_status: str = "pending"
    founder_reason: str | None = None
    founder_hypothesis_id: int | None = None
    founder_stance: str | None = None
    founder_level: int | None = None
    edits: list[Any] = Field(default_factory=list, sa_column=Column(JSON))
    needs_eye: bool = False
    translation_en: str | None = None


class CoachingNote(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    interview_id: int = Field(foreign_key="interview.id", index=True)
    kind: str
    turn_ids: list[int] = Field(default_factory=list, sa_column=Column(JSON))
    quote: str = ""
    suggestion: str = ""


class VerdictRound(SQLModel, table=True):
    """One blind-then-reveal verdict round for a hypothesis (replaces the spec's Verdict)."""

    id: int | None = Field(default=None, primary_key=True)
    hypothesis_id: int = Field(foreign_key="hypothesis.id", index=True)
    round_no: int = 1
    thread_id: str = ""
    status: str = "awaiting_blind"  # awaiting_blind | revealed | final
    founder_blind_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON))
    agent_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON))
    with_edits_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON))
    steelman_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON))
    founder_response: str | None = None
    founder_final_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON))
    snapshot_at: datetime = Field(default_factory=utcnow)


class Decision(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    choice: str
    rationale: str = ""
    at: datetime = Field(default_factory=utcnow)
    tripwires: list[Any] = Field(default_factory=list, sa_column=Column(JSON))
    status: str = "open"  # open | reopened | superseded


class Challenge(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    card_id: int = Field(foreign_key="evidencecard.id", index=True)
    founder_text: str
    outcome: str | None = None
    agent_text: str | None = None
    cited_turns: list[int] = Field(default_factory=list, sa_column=Column(JSON))
    at: datetime = Field(default_factory=utcnow)


class Action(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    kind: str  # email_draft | share_report
    payload: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    status: str = "pending"  # pending | approved | rejected | exported
    decided_at: datetime | None = None


class RunLog(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    step: str
    provider: str = ""
    model: str = ""
    prompt_version: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int = 0
    cache_hit: bool = False
    fallback_from: str | None = None
    interview_id: int | None = None
    project_id: int | None = None
    at: datetime = Field(default_factory=utcnow)


class LlmCache(SQLModel, table=True):
    key: str = Field(primary_key=True)
    value_json: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utcnow)


class UiEvent(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(index=True)
    screen: str
    event: str  # enter | leave
    at: datetime = Field(default_factory=utcnow)
