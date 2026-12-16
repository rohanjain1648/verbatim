"""Follow-up email drafts for the approval queue (spec 4 step 11).

A draft is only ever a draft: the founder approves it, then downloads an `.eml` file or opens a
`mailto:` link. Placeholder tokens stay in the stored body; real names are filled in locally when
the founder reads or exports it, never before.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from verbatim.llm.schemas import FollowupEmailOut


@dataclass(frozen=True)
class InterviewSummary:
    id: int
    pseudonym: str
    language: str
    highlights: list[str]
    referral_profile: str = ""
    kind: str = "thank_you"  # "thank_you" | "referral"


@dataclass(frozen=True)
class EmailDraft:
    interview_id: int
    subject: str
    body: str


def draft_followups(
    client,
    interviews: Sequence[InterviewSummary],
    *,
    privacy_mode: str | None = None,
) -> list[EmailDraft]:
    """Draft one follow-up email per interview, keeping placeholders in `body`."""
    drafts = []
    for iv in interviews:
        highlights = "\n".join(f"- {h}" for h in iv.highlights) or "- Thank you for speaking with me."
        out = client.complete_json(
            "fast",
            "followup_email",
            {
                "kind": iv.kind,
                "language": iv.language,
                "interviewee": iv.pseudonym,
                "highlights": highlights,
                "referral_profile": iv.referral_profile,
            },
            FollowupEmailOut,
            content="interview",
            step="followup_email",
            interview_id=iv.id,
            privacy_mode=privacy_mode,
        )
        assert isinstance(out, FollowupEmailOut)
        drafts.append(EmailDraft(iv.id, out.subject.strip(), out.body.strip()))
    return drafts
