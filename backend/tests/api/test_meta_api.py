"""Cost meter, card trace, and thinking-time telemetry (Task 21)."""

from pipeline.stubs import make_interview
from sqlmodel import Session

from verbatim.models import Challenge, EvidenceCard, RunLog


def test_cost_meter_always_zero_euros(client_api, api_engine, project):
    iid = make_interview(api_engine, project, status="done")
    with Session(api_engine) as s:
        s.add(RunLog(step="extract", provider="groq", model="m", prompt_version="1",
                     tokens_in=200, tokens_out=50, interview_id=iid, fallback_from="groq/old"))
        s.add(RunLog(step="extract", provider="groq", model="m", prompt_version="1",
                     tokens_in=0, tokens_out=0, cache_hit=True, project_id=project))
        s.commit()
    c = client_api.get(f"/api/projects/{project}/cost").json()
    assert c["euros"] == "€0.00" and c["calls"] == 2 and c["cache_hits"] == 1 and c["fallbacks"] == 1
    assert c["tokens_in"] == 200 and c["tokens_out"] == 50
    assert c["by_step"] == [{"step": "extract", "tokens": 250, "calls": 2}]


def test_card_trace_returns_interview_runs(client_api, api_engine, project):
    iid = make_interview(api_engine, project, status="done")
    with Session(api_engine) as s:
        card = EvidenceCard(interview_id=iid, turn_ids=[1], quote="x", char_span=[0, 1],
                            stance="supports", level=4, model="m", prompt_version="1+abc")
        s.add(card)
        s.commit()
        s.add_all([
            RunLog(step="extract", provider="groq", model="m", prompt_version="1+abc", interview_id=iid),
            RunLog(step="challenge", provider="groq", model="m", prompt_version="1+abc", interview_id=iid),
            Challenge(card_id=card.id, founder_text="why"),
        ])
        s.commit()
        cid = card.id
    trace = client_api.get(f"/api/cards/{cid}/trace").json()
    assert trace["prompt_version"] == "1+abc"
    assert [r["step"] for r in trace["runs"]] == ["extract", "challenge"]


def test_thinking_time_share_and_unpaired_cap(client_api, project):
    for screen, ev, at in [
        ("board", "enter", 0), ("board", "leave", 300),
        ("verdict", "enter", 300), ("verdict", "leave", 600),
    ]:
        client_api.post("/api/telemetry", json={"project_id": project, "screen": screen, "event": ev, "at": at})
    assert client_api.get(f"/api/projects/{project}/thinking-time").json() == {
        "judgment_s": 300, "grunt_s": 300, "share": 0.5,
    }
    assert client_api.post("/api/telemetry", json={"project_id": project, "screen": "nope", "event": "enter"}).status_code == 422
