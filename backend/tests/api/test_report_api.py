"""Evidence report, customer language bank, and PII-checked share export (Task 20)."""

import pytest
from pipeline.stubs import make_interview, make_project
from sqlmodel import Session

from verbatim.models import Action, Decision, EvidenceCard, PiiMap
from verbatim.report.build import build_report, language_bank, render_html, render_markdown


@pytest.fixture
def fournil_like_cards(api_engine, project):
    iid = make_interview(api_engine, project, status="done", pseudonym="Interviewee B", language="fr")
    with Session(api_engine) as s:
        cards = [
            EvidenceCard(interview_id=iid, turn_ids=[1], quote="on jette 40 baguettes",
                         char_span=[0, 21], stance="supports", level=4,
                         kinds=["behaviour", "money"], translation_en="we throw away 40 baguettes"),
            EvidenceCard(interview_id=iid, turn_ids=[2], quote="super idée", char_span=[0, 10],
                         stance="supports", level=0, kinds=["compliment"]),
            EvidenceCard(interview_id=iid, turn_ids=[3], quote="c'est pénible", char_span=[0, 13],
                         stance="supports", level=3, kinds=["emotion"], founder_status="rejected"),
        ]
        s.add_all(cards)
        s.commit()
        for c in cards:
            s.refresh(c)
        return cards


def test_language_bank_filters_and_keeps_original(fournil_like_cards):
    by_id = {c.id: c for c in fournil_like_cards}
    bank = language_bank(fournil_like_cards)
    assert len(bank) == 1
    assert all(b["quote"] == by_id[b["card_id"]].quote for b in bank)
    assert not any(b["kinds"] == ["compliment"] for b in bank)
    assert bank[0]["translation_label"] == "Machine translation (not evidence)"


def test_report_has_no_real_names(api_engine):
    pid = make_project(api_engine)
    iid = make_interview(api_engine, pid, status="done", pseudonym="Interviewee B")
    with Session(api_engine) as s:
        s.add(PiiMap(interview_id=iid, placeholder="[PERSON_1]", original="Marie Dubois"))
        s.add(EvidenceCard(interview_id=iid, turn_ids=[1], quote="[PERSON_1] bins 40 loaves",
                           char_span=[0, 25], stance="supports", level=4, kinds=["behaviour"]))
        s.commit()
        report = build_report(s, pid)
    md, html = render_markdown(report), render_html(report)
    assert "Marie Dubois" not in md and "Marie Dubois" not in html
    assert "Interviewee B" in md and "[PERSON_1]" in md


def test_share_blocked_on_pii_and_exported_when_clean(client_api, api_engine, project):
    iid = make_interview(api_engine, project, status="done", pseudonym="Interviewee B")
    with Session(api_engine) as s:
        s.add(EvidenceCard(interview_id=iid, turn_ids=[1], quote="we use Excel",
                           char_span=[0, 12], stance="supports", level=3, kinds=["workaround"]))
        s.commit()
    share = client_api.post(f"/api/projects/{project}/share").json()
    assert client_api.get(f"/api/actions/{share['id']}/export?format=md").status_code == 409
    client_api.post(f"/api/actions/{share['id']}/approve")
    ok = client_api.get(f"/api/actions/{share['id']}/export?format=md")
    assert ok.status_code == 200 and "Excel" in ok.text

    with Session(api_engine) as s:
        s.add(Decision(project_id=project, choice="persevere", rationale="Email marie@example.com"))
        leaked = Action(kind="share_report", payload={"project_id": project}, status="approved")
        s.add(leaked)
        s.commit()
        leaked_id = leaked.id
    r = client_api.get(f"/api/actions/{leaked_id}/export?format=md")
    assert r.status_code == 409
    assert r.json()["detail"]["detail"] == "Personal data found in report"
    assert "EMAIL_ADDRESS" in r.json()["detail"]["entities"]
