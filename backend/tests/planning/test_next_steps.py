"""Next-interview plan and follow-up drafts (Task 19)."""

from pathlib import Path

from evidence.stubs import StubClient
from judgment.helpers import T, cv, metas

from verbatim.evidence.extract import HypothesisBrief
from verbatim.judgment.verdict import compute_verdict
from verbatim.llm.schemas import ClassifyQuestionsOut, FollowupEmailOut, NextInterviewOut
from verbatim.planning.followup_emails import InterviewSummary, draft_followups
from verbatim.planning.next_interview import Gaps, gaps, next_interview_plan

HYPS = [
    HypothesisBrief("H1", "Bakers waste bread", "problem"),
    HypothesisBrief("H2", "Bakers pay 30 euros", "wtp"),
]
GAPS = Gaps(thin_hypotheses=["H2"], missing_segments=["franchise"], counts={"n_interviews": 3})


def test_gaps_sorts_thin_hypotheses_by_strong_interviewee_count():
    interviews = metas(n=4, segments={i: "indep" for i in range(1, 5)})
    h1 = compute_verdict([cv(i, "supports", 4, hypothesis_id=1) for i in (1, 2, 3)], interviews, 1, 3, T)
    h2 = compute_verdict([cv(1, "supports", 1, hypothesis_id=2)], interviews, 2, 3, T)
    h3 = compute_verdict([cv(1, "supports", 4, hypothesis_id=3), cv(2, "contradicts", 4, hypothesis_id=3)],
                         interviews, 3, 3, T)
    g = gaps({"H1": h1, "H2": h2, "H3": h3}, interviews, ["indep", "franchise"])
    assert g.thin_hypotheses == ["H2", "H3"] and g.missing_segments == ["franchise"]


def test_plan_questions_pass_linter():
    plan_out = NextInterviewOut.model_validate({
        "priorities": [{"hypothesis": "H2", "why": "Only compliments so far."}],
        "who_next": [{"profile": "Franchise manager", "segment": "franchise", "why": "Unheard"}],
        "script": [
            {"question": "Would you pay 30 euros a month for this?", "purpose": "p", "hypothesis": "H2"},
            {"question": "Don't you hate waste?", "purpose": "p", "hypothesis": "H1"},
            {"question": "Tell me about the last time you threw bread away?", "purpose": "p", "hypothesis": "H1"},
        ],
    })
    lint_out = ClassifyQuestionsOut.model_validate({
        "classifications": [
            {"idx": 1, "flags": ["leading"], "reason": "r",
             "rewrite": "How much bread did you throw away yesterday?"},
            {"idx": 2, "flags": [], "reason": "", "rewrite": None},
        ]
    })
    stub = StubClient(replies=[plan_out, lint_out])
    plan = next_interview_plan(stub, GAPS, HYPS)
    joined = " ".join(plan.questions)
    assert "Would you" not in joined and "Don't you hate" not in joined
    assert "How much bread did you throw away yesterday?" in plan.questions
    assert stub.calls[0]["content"] == "non_personal"


def test_draft_followups_keeps_placeholders():
    stub = StubClient(replies=[FollowupEmailOut(subject="Thanks", body="Hi [PERSON_1],\n[YOUR NAME]")])
    [d] = draft_followups(stub, [InterviewSummary(1, "[PERSON_1]", "en", ["we bin 40 baguettes"])])
    assert "[PERSON_1]" in d.body and d.subject == "Thanks"


def test_no_send_code_in_package():
    root = Path(__file__).resolve().parents[2] / "verbatim"
    src = "\n".join(p.read_text(encoding="utf-8") for p in root.rglob("*.py"))
    assert "smtplib" not in src and "gmail.send" not in src
