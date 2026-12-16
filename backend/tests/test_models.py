from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, select

import verbatim.db as vdb
from verbatim.db import get_session, init_db, make_engine, session_for
from verbatim.domain import (
    LEVEL_NAMES,
    VERDICT_RANK,
    CardView,
    Level,
    Stance,
    Verdict,
)
from verbatim.models import (
    Decision,
    EvidenceCard,
    Hypothesis,
    Interview,
    LlmCache,
    Project,
    RunLog,
    VerdictRound,
)


def test_card_roundtrip_keeps_model_and_founder_grades(tmp_path):
    eng = make_engine(tmp_path / "t.db")
    init_db(eng)
    with Session(eng) as s:
        p = Project(
            name="Fournil", idea="x", segments=["boulangerie"], privacy_mode="standard"
        )
        s.add(p)
        s.commit()
        h = Hypothesis(
            project_id=p.id, code="H1", statement="s", type="problem", k_threshold=3,
            falsify_text="f", prior_confidence=70, version=1, history=[],
        )
        i = Interview(
            project_id=p.id, pseudonym="Baker A", segment="indep", relationship="stranger",
            language="en", consent_at=datetime.now(UTC), source_type="vtt", status="new",
            content_hash="abc",
        )
        s.add_all([h, i])
        s.commit()
        c = EvidenceCard(
            interview_id=i.id, turn_ids=[3], quote="we bin 40 baguettes", char_span=[0, 19],
            hypothesis_id=h.id, stance="supports", level=4, kinds=["behaviour"], rationale="r",
            confidence=0.9, model="m", prompt_version="1", founder_status="edited",
            founder_level=2,
        )
        s.add(c)
        s.commit()
        s.refresh(c)
        assert (c.level, c.founder_level) == (4, 2)
        assert c.turn_ids == [3] and c.char_span == [0, 19]
        assert c.founder_status == "edited"
        assert c.needs_eye is False and c.edits == [] and c.second_opinion is None


def test_card_defaults_and_extras(tmp_path):
    eng = make_engine(tmp_path / "t.db")
    init_db(eng)
    with Session(eng) as s:
        p = Project(name="n", idea="i", segments=[], privacy_mode="sensitive")
        s.add(p)
        s.commit()
        assert p.interviewer_name is None and p.created_at.tzinfo is not None
        h = Hypothesis(
            project_id=p.id, code="H1", statement="s", type="wtp", k_threshold=3,
            falsify_text="f", prior_confidence=50, version=1, history=[],
        )
        s.add(h)
        s.commit()
        assert h.new_evidence is False and h.locked_at is None
        vr = VerdictRound(hypothesis_id=h.id, round_no=1, thread_id="t", status="awaiting_blind")
        d = Decision(
            project_id=p.id, choice="pivot", rationale="r",
            tripwires=[{"hypothesis_id": h.id, "stance": "supports", "min_level": 3}],
        )
        s.add_all([vr, d, LlmCache(key="k", value_json={"a": 1}), RunLog(step="extract")])
        s.commit()
        assert d.status == "open" and vr.founder_blind_json is None
        assert s.get(LlmCache, "k").value_json == {"a": 1}
        assert s.exec(select(RunLog)).one().project_id is None


def test_domain_constants():
    assert LEVEL_NAMES[Level.L5] == "Commitment / money"
    assert LEVEL_NAMES[Level.L0] == "Compliment"
    assert [v.value for v in Verdict] == [
        "Supported", "Contradicted", "Mixed", "Not enough evidence",
    ]
    assert VERDICT_RANK[Verdict.CONTRADICTED] < VERDICT_RANK[Verdict.SUPPORTED]
    cv = CardView(
        id=1, interview_id=1, hypothesis_id=None, stance=Stance.SUPPORTS, level=Level.L4,
        status="pending", founder_hypothesis_id=None, founder_stance=None, founder_level=None,
    )
    assert cv.level == 4


def test_get_session_resolves_engine_via_engine_for_request(tmp_path, monkeypatch):
    eng = make_engine(tmp_path / "x" / "t.db")
    init_db(eng)
    monkeypatch.setattr(vdb, "engine_for_request", lambda request: eng)
    app = FastAPI()

    @app.get("/n")
    def n(s: Annotated[Session, Depends(get_session)]):
        s.add(Project(name="a", idea="b", segments=[], privacy_mode="standard"))
        s.commit()
        return {"n": len(s.exec(select(Project)).all())}

    assert TestClient(app).get("/n").json() == {"n": 1}
    gen = session_for(eng)
    s = next(gen)
    assert len(s.exec(select(Project)).all()) == 1
    gen.close()


def test_make_engine_creates_parent_dirs(tmp_path):
    eng = make_engine(tmp_path / "a" / "b" / "t.db")
    init_db(eng)
    assert (tmp_path / "a" / "b" / "t.db").exists()
