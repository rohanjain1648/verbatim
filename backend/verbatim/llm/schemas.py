"""Pydantic output schemas for LLM steps. Each prompt's JSON schema is mirrored here."""

from pydantic import AliasChoices, BaseModel, Field, field_validator

from verbatim.domain import CardKind, Speaker, Stance

RATIONALE_MAX_CHARS = 200


class TranslateOut(BaseModel):
    translation: str


def _no_hypothesis_is_none(value: str | None) -> str | None:
    if value is None or value.strip().lower() in {"", "none", "null"}:
        return None
    return value.strip()


def _limit_rationale(value: str) -> str:
    # A wordy rationale is trimmed, not an error: it is a note, not evidence.
    return value.strip()[:RATIONALE_MAX_CHARS]


def _clamp_confidence(value: float) -> float:
    return min(1.0, max(0.0, value))


class CardDraft(BaseModel):
    """One evidence card as the model proposes it. The quote is not yet verified."""

    quote: str
    turn_ids: list[int]
    # The prompt asks for "hypothesis" ("H1", or "none"); the stored name is hypothesis_code.
    # Both spellings validate, so a cached `model_dump()` reads back like the model's reply.
    hypothesis_code: str | None = Field(
        default=None, validation_alias=AliasChoices("hypothesis", "hypothesis_code")
    )
    stance: Stance
    level: int = Field(ge=0, le=5)
    kinds: list[CardKind] = Field(default_factory=list)
    rationale: str = ""
    confidence: float = Field(allow_inf_nan=False)

    _hypothesis = field_validator("hypothesis_code")(_no_hypothesis_is_none)
    _rationale = field_validator("rationale")(_limit_rationale)
    _confidence = field_validator("confidence")(_clamp_confidence)


class ExtractOut(BaseModel):
    cards: list[CardDraft]


class SecondOpinionOut(BaseModel):
    """The second grader's independent regrade of one statement (prompt `second_opinion`)."""

    hypothesis_code: str | None = Field(
        default=None, validation_alias=AliasChoices("hypothesis", "hypothesis_code")
    )
    stance: Stance
    level: int = Field(ge=0, le=5)
    confidence: float = Field(allow_inf_nan=False)
    rationale: str = ""

    _hypothesis = field_validator("hypothesis_code")(_no_hypothesis_is_none)
    _rationale = field_validator("rationale")(_limit_rationale)
    _confidence = field_validator("confidence")(_clamp_confidence)


class LintSuggestion(BaseModel):
    """One suggestion of the lint prompt (`hypothesis_lint`): a kind and a short text.

    `kind` stays a plain string: a kind this app does not show is dropped by the caller, and
    must not fail the whole reply (and cost a repair call).
    """

    kind: str
    text: str = ""


class HypothesisLintOut(BaseModel):
    suggestions: list[LintSuggestion]


def _known_speaker_or_unknown(value: object) -> object:
    # Only the two roles the prompt defines are trusted; anything else ("narrator", "Speaker A",
    # "", null) means the model could not place the turn. Case and padding are forgiven.
    if isinstance(value, str) and value.strip().lower() in {"interviewer", "interviewee"}:
        return value.strip().lower()
    return Speaker.UNKNOWN


class SpeakerLabel(BaseModel):
    idx: int
    speaker: Speaker
    confidence: float = Field(default=0.0, allow_inf_nan=False)

    _speaker = field_validator("speaker", mode="before")(_known_speaker_or_unknown)
    _confidence = field_validator("confidence")(_clamp_confidence)


class SpeakerLabelOut(BaseModel):
    """The speaker labeller's reply for one batch of turns (prompt `speaker_label`)."""

    labels: list[SpeakerLabel]


class QuestionClassification(BaseModel):
    """The coach's reading of one interviewer question (prompt `classify_questions`).

    `flags` stay plain strings: a flag this app does not know is dropped by the caller, and
    must not fail the whole reply (and cost a repair call).
    """

    idx: int
    flags: list[str] = Field(default_factory=list)
    reason: str = ""
    rewrite: str | None = None


class ClassifyQuestionsOut(BaseModel):
    classifications: list[QuestionClassification]


class FollowupCheck(BaseModel):
    """Whether the interviewer missed a follow-up after one interviewee turn (`followup_check`)."""

    turn_idx: int
    missed: bool
    quote: str = ""
    why: str = ""
    suggested_followup: str | None = None


class FollowupCheckOut(BaseModel):
    checks: list[FollowupCheck]


class ChallengeRevision(BaseModel):
    hypothesis: str | None = None
    stance: Stance
    level: int = Field(ge=0, le=5)

    _hypothesis = field_validator("hypothesis")(_no_hypothesis_is_none)


class ChallengeCitation(BaseModel):
    turn_id: int
    quote: str


class ChallengeOut(BaseModel):
    """The re-reader's answer to a founder's challenge of one card (prompt `challenge`)."""

    outcome: str  # "upheld" | "revised"; anything else is read as upheld by the caller
    explanation: str = ""
    revision: ChallengeRevision | None = None
    citations: list[ChallengeCitation] = Field(default_factory=list)


class NarrativeOut(BaseModel):
    """The verdict narrative (prompt `verdict_narrative`)."""

    narrative: str
    cited_cards: list[int] = Field(default_factory=list)


class SteelmanOut(BaseModel):
    """Steelman the No (prompt `steelman`)."""

    text: str
    cited_cards: list[int] = Field(default_factory=list)


class PriorityOut(BaseModel):
    hypothesis: str | None = None
    why: str = ""


class WhoNextOut(BaseModel):
    profile: str
    segment: str = ""
    why: str = ""


class ScriptQuestionOut(BaseModel):
    question: str
    purpose: str = ""
    hypothesis: str | None = None


class NextInterviewOut(BaseModel):
    """The next-interview plan (prompt `next_interview`)."""

    priorities: list[PriorityOut] = Field(default_factory=list)
    who_next: list[WhoNextOut] = Field(default_factory=list)
    script: list[ScriptQuestionOut] = Field(default_factory=list)


class FollowupEmailOut(BaseModel):
    """One follow-up email draft (prompt `followup_email`)."""

    subject: str
    body: str
