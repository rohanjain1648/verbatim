"""Unit tests for the evidence report and customer language bank (Task 20)."""

import pytest
from pipeline.stubs import make_interview, make_project
from sqlmodel import Session

from verbatim.db import init_db, make_engine
from verbatim.models import EvidenceCard, PiiMap
from verbatim.report.build import build_report, language_bank, render_html, render_markdown


@pytest.fixture
def report_engine(tmp_path):
    eng = make_engine(tmp_path / "report.db")
    init_db(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def fournil_like_cards(report_engine):
    pid = make_project(report_engine)
    iid = make_interview(report_engine, pid, status="done", pseudonym="Interviewee B", language="fr")
    with Session(report_engine) as s:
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


def test_report_has_no_real_names(report_engine):
    pid = make_project(report_engine)
    iid = make_interview(report_engine, pid, status="done", pseudonym="Interviewee B")
    with Session(report_engine) as s:
        s.add(PiiMap(interview_id=iid, placeholder="[PERSON_1]", original="Marie Dubois"))
        s.add(EvidenceCard(interview_id=iid, turn_ids=[1], quote="[PERSON_1] bins 40 loaves",
                           char_span=[0, 25], stance="supports", level=4, kinds=["behaviour"]))
        s.commit()
        report = build_report(s, pid)
    md, html = render_markdown(report), render_html(report)
    assert "Marie Dubois" not in md and "Marie Dubois" not in html
    assert "Interviewee B" in md and "[PERSON_1]" in md
