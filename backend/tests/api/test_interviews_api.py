"""The interviews API (Task 11b): upload, paste, speaker check, retry, progress events."""

import asyncio
import threading
from contextlib import contextmanager

from fastapi.testclient import TestClient
from pipeline.stubs import make_interview, make_project
from sqlmodel import Session, select

from verbatim import db
from verbatim.api import deps, sse
from verbatim.api.main import app
from verbatim.api.sse import EventBroker, progress_stream
from verbatim.domain import ParsedTurn, Speaker
from verbatim.ingest.audio import Chunk
from verbatim.models import Interview, PiiMap, Turn
from verbatim.pipeline import interview_graph
from verbatim.pipeline.service import set_status

from .conftest import upload, upload_bytes, wait_status

NAMED_TXT = (
    "Rohan: Thanks for your time, Marie Dubois. How do you buy bread?\n"
    "Marie: I walk to the shop. Dubois family members call 06 12 34 56 78 when it is closed.\n"
)


# ------------------------------------------------------------------ the brief's tests


def test_labelled_vtt_runs_to_done(client_api, project, cards_for):
    r = upload(client_api, project, "zoom.vtt", consent=True)
    assert r.status_code == 200 and set(r.json()) == {"id", "status"}
    wait_status(client_api, r.json()["id"], "done")
    assert cards_for(r.json()["id"])


def test_unlabelled_interview_pauses_for_speaker_check(client_api, project, cards_for):
    r = upload(client_api, project, "wall.txt", consent=True)
    wait_status(client_api, r.json()["id"], "awaiting_speaker_check")
    check = client_api.post(
        f"/api/interviews/{r.json()['id']}/speaker-check", json={"overrides": {"0": "interviewer"}}
    )
    assert check.status_code == 200
    wait_status(client_api, r.json()["id"], "done")
    assert cards_for(r.json()["id"])


def test_consent_required(client_api, project):
    r = upload(client_api, project, "zoom.vtt", consent=False)
    assert r.status_code == 422 and r.json()["detail"] == "Consent is required"


def test_duplicate_upload_409(client_api, project):
    a = upload(client_api, project, "zoom.vtt", consent=True)
    b = upload(client_api, project, "zoom.vtt", consent=True)
    assert b.status_code == 409 and b.json()["existing_id"] == a.json()["id"]


def test_empty_upload_422(client_api, project):
    r = upload_bytes(client_api, project, b"", consent=True)
    assert r.status_code == 422 and r.json()["detail"] == "Transcript is empty"


def test_failed_step_marks_interview_failed_with_retry(client_api_llm_breaks_once, project):
    api = client_api_llm_breaks_once
    r = upload(api, project, "zoom.vtt", consent=True)
    body = wait_status(api, r.json()["id"], "failed")
    assert body["error"].startswith("extract:")
    assert api.post(f"/api/interviews/{r.json()['id']}/retry").status_code == 200
    wait_status(api, r.json()["id"], "done")


def test_models_never_see_real_names(client_api_spy, project):
    upload(client_api_spy, project, "zoom.vtt", consent=True, known_terms=["Marie Dubois"])
    assert client_api_spy.llm_spy.all_prompt_text()
    assert all("Marie Dubois" not in v for v in client_api_spy.llm_spy.all_prompt_text())


# ------------------------------------------------------------------ privacy and display


def test_names_in_the_text_are_hidden_from_models_but_shown_to_the_founder(
    client_api_spy, project, api_engine
):
    r = upload_bytes(
        client_api_spy, project, NAMED_TXT.encode(), name="call.txt", consent=True,
        interviewee_name="marie dubois", known_terms=["Fournil"],
    )  # fmt: skip
    interview_id = r.json()["id"]
    body = wait_status(client_api_spy, interview_id, "done")
    prompts = "\n".join(client_api_spy.llm_spy.all_prompt_text())
    assert "Marie" not in prompts and "Dubois" not in prompts and "06 12 34 56 78" not in prompts
    with Session(api_engine) as session:
        stored = " ".join(t.text_pseudo for t in session.exec(select(Turn)).all())
        originals = {p.original for p in session.exec(select(PiiMap)).all()}
    assert "Dubois" not in stored and "Marie Dubois" in originals  # the name was title-cased
    # the founder sees the real words again
    assert body["turns"][0]["text"] == "Thanks for your time, Marie Dubois. How do you buy bread?"
    assert body["turns"][1]["speaker"] == "interviewee"
    assert "Dubois family" in body["turns"][1]["text"]


def test_get_interview_returns_metadata_and_turns(client_api, project):
    r = upload(client_api, project, "zoom.vtt", consent=True, segment="cafes")
    body = wait_status(client_api, r.json()["id"], "done")
    assert body["pseudonym"] == "P1" and body["segment"] == "cafes"
    assert body["source_type"] == "vtt" and body["language"] == "en"
    assert body["consent_at"] is not None and body["error"] is None
    assert [t["idx"] for t in body["turns"]] == [0, 1, 2, 3]
    assert body["turns"][1]["start_s"] == 12.5
    assert client_api.get("/api/interviews/999").status_code == 404


def test_paste_runs_like_an_upload(client_api, project, cards_for, api_engine):
    payload = {"text": NAMED_TXT, "pseudonym": "P2", "segment": "bakers", "consent": True}
    r = client_api.post(f"/api/projects/{project}/interviews/paste", json=payload)
    assert r.status_code == 200
    wait_status(client_api, r.json()["id"], "done")
    assert cards_for(r.json()["id"])
    with Session(api_engine) as session:
        assert session.get(Interview, r.json()["id"]).source_type == "paste"
    again = client_api.post(f"/api/projects/{project}/interviews/paste", json=payload)
    assert again.status_code == 409 and again.json() == {"existing_id": r.json()["id"]}


def test_paste_needs_consent_and_text(client_api, project):
    base = {"pseudonym": "P2", "segment": "bakers"}
    no_consent = client_api.post(
        f"/api/projects/{project}/interviews/paste", json={**base, "text": "x", "consent": False}
    )
    assert no_consent.status_code == 422 and no_consent.json()["detail"] == "Consent is required"
    blank = client_api.post(
        f"/api/projects/{project}/interviews/paste", json={**base, "text": "  \n", "consent": True}
    )
    assert blank.status_code == 422 and blank.json()["detail"] == "Transcript is empty"


def test_a_transcript_with_no_cues_is_empty(client_api, project):
    r = upload_bytes(
        client_api, project, b"WEBVTT\n\nNOTE nothing here\n", name="x.vtt", consent=True
    )
    assert r.status_code == 422 and r.json()["detail"] == "Transcript is empty"


def test_the_same_file_in_another_project_is_not_a_duplicate(client_api, project, api_engine):
    other = make_project(api_engine)
    assert upload(client_api, project, "zoom.vtt", consent=True).status_code == 200
    assert upload(client_api, other, "zoom.vtt", consent=True).status_code == 200


def test_unknown_project_and_unsupported_files(client_api, project):
    assert upload(client_api, 999, "zoom.vtt", consent=True).status_code == 404
    r = upload_bytes(client_api, project, b"%PDF-1.7", name="notes.pdf", consent=True)
    assert r.status_code == 422 and r.json()["detail"] == "Unsupported file type"
    r = upload_bytes(client_api, project, b"\xff\xfe\x00bad", name="bad.txt", consent=True)
    assert r.status_code == 422 and r.json()["detail"] == "Transcript must be UTF-8 text"


def test_missing_metadata_is_a_validation_error(client_api, project):
    r = upload(client_api, project, "zoom.vtt", consent=True, pseudonym="")
    assert r.status_code == 422


def test_an_audio_upload_is_saved_transcribed_and_deleted(
    client_api, project, api_engine, api_settings, monkeypatch
):
    seen: list[bytes] = []

    @contextmanager
    def chunks(src):
        seen.append(src.read_bytes())
        yield [Chunk(src, 0.0)]

    def transcribe(chunks, engine, language, **kwargs):
        return [ParsedTurn(0, Speaker.UNKNOWN, None, 0.0, 2.0, "How do you buy bread?")]

    monkeypatch.setattr(interview_graph, "reencoded_chunks", chunks)
    monkeypatch.setattr(interview_graph, "transcribe", transcribe)
    r = upload_bytes(client_api, project, b"ID3 fake mp3", name="call.MP3", consent=True)
    interview_id = r.json()["id"]
    body = wait_status(client_api, interview_id, "awaiting_speaker_check")
    assert body["source_type"] == "audio" and body["audio_deleted_at"] is not None
    assert seen == [b"ID3 fake mp3"]
    assert list(api_settings.uploads_dir.iterdir()) == []  # the audio is gone


# ------------------------------------------------------------------ speaker check


def test_speaker_check_shows_guessed_turns_and_raw_speakers(client_api, project):
    labelled_unknown = (
        "Speaker A: How do you buy bread?\n\nSpeaker B: At the corner shop, Marie Dubois."
    )
    r = upload_bytes(
        client_api, project, labelled_unknown.encode(), name="call.txt", consent=True,
        known_terms=["Marie Dubois"],
    )  # fmt: skip
    interview_id = r.json()["id"]
    wait_status(client_api, interview_id, "awaiting_speaker_check")
    check = client_api.get(f"/api/interviews/{interview_id}/speaker-check").json()
    assert check["raw_speakers"] == ["Speaker A", "Speaker B"]
    assert [(t["idx"], t["speaker"], t["raw_speaker"]) for t in check["turns"]] == [
        (0, "interviewer", "Speaker A"),
        (1, "interviewee", "Speaker B"),
    ]
    assert check["turns"][1]["text"] == "At the corner shop, Marie Dubois."  # re-identified
    done = client_api.post(
        f"/api/interviews/{interview_id}/speaker-check",
        json={"interviewer_raw_speaker": "Speaker B", "overrides": {}},
    )
    assert done.status_code == 200
    body = wait_status(client_api, interview_id, "done")
    assert [t["speaker"] for t in body["turns"]] == ["interviewee", "interviewer"]


def test_speaker_check_shows_at_most_ten_turns(client_api, project):
    text = "\n\n".join(f"Line {i} about bread." for i in range(14))
    r = upload_bytes(client_api, project, text.encode(), name="long.txt", consent=True)
    wait_status(client_api, r.json()["id"], "awaiting_speaker_check")
    check = client_api.get(f"/api/interviews/{r.json()['id']}/speaker-check").json()
    assert len(check["turns"]) == 10 and check["raw_speakers"] == []


def test_speaker_check_rejects_bad_answers_and_wrong_states(client_api, project):
    r = upload(client_api, project, "wall.txt", consent=True)
    interview_id = r.json()["id"]
    wait_status(client_api, interview_id, "awaiting_speaker_check")
    url = f"/api/interviews/{interview_id}/speaker-check"
    assert client_api.post(url, json={"overrides": {"7": "interviewer"}}).status_code == 422
    assert client_api.post(url, json={"overrides": {"0": "narrator"}}).status_code == 422
    assert client_api.post(url, json={"interviewer_raw_speaker": "Nobody"}).status_code == 422
    assert client_api.post(f"/api/interviews/{interview_id}/retry").status_code == 409
    client_api.post(url, json={"overrides": {"0": "interviewer"}})
    wait_status(client_api, interview_id, "done")
    assert client_api.get(url).status_code == 409
    assert client_api.post(url, json={"overrides": {}}).status_code == 409
    assert client_api.get("/api/interviews/999/speaker-check").status_code == 404


# ------------------------------------------------------------------ progress events


def test_the_broker_fans_events_out_across_threads():
    broker = EventBroker()
    loop = asyncio.new_event_loop()
    try:
        first = loop.run_until_complete(_subscribe(broker, 1))
        second = loop.run_until_complete(_subscribe(broker, 1))
        other = loop.run_until_complete(_subscribe(broker, 2))
        event = {"interview_id": 5, "step": "parse", "status": "running"}
        worker = threading.Thread(target=broker.publish, args=(1, event))
        worker.start()
        worker.join()
        got = loop.run_until_complete(asyncio.wait_for(first.get(), 1))
        assert got == event
        assert loop.run_until_complete(asyncio.wait_for(second.get(), 1)) == event
        loop.run_until_complete(asyncio.sleep(0))
        assert other.empty()
        broker.unsubscribe(1, first)
        broker.publish(1, event)
        loop.run_until_complete(asyncio.sleep(0))
        assert first.empty() and second.qsize() == 1
    finally:
        loop.close()
    broker.publish(1, event)  # a closed loop is dropped, not raised


async def _subscribe(broker: EventBroker, project_id: int) -> asyncio.Queue:
    return broker.subscribe(project_id)


def test_the_stream_yields_progress_events_as_sse_json():
    broker = EventBroker()

    async def scenario() -> dict:
        stream = progress_stream(broker, 3)
        pending = asyncio.ensure_future(anext(stream))
        await asyncio.sleep(0)  # the stream subscribes before it waits
        broker.publish(3, {"interview_id": 9, "step": "extract", "status": "complete"})
        message = await asyncio.wait_for(pending, 1)
        await stream.aclose()
        assert broker.subscriber_count(3) == 0  # closing the stream unsubscribes
        return message

    message = asyncio.run(scenario())
    assert message["event"] == "progress"
    assert message["data"] == '{"interview_id": 9, "step": "extract", "status": "complete"}'


def test_uploads_publish_progress_to_the_projects_subscribers(client_api, project, monkeypatch):
    seen: list[tuple[int, dict]] = []
    monkeypatch.setattr(sse.broker, "publish", lambda pid, event: seen.append((pid, event)))
    r = upload(client_api, project, "zoom.vtt", consent=True)
    wait_status(client_api, r.json()["id"], "done")
    assert {pid for pid, _ in seen} == {project}
    assert ("extract", "complete") in {(e["step"], e["status"]) for _, e in seen}
    assert seen[-1][1] == {"interview_id": r.json()["id"], "step": "pipeline", "status": "done"}


def test_events_for_an_unknown_project_404(client_api):
    assert client_api.get("/api/projects/999/events").status_code == 404


def test_the_default_graph_is_one_per_process_on_the_configured_checkpoints(
    api_settings, monkeypatch
):
    monkeypatch.setattr(deps, "get_settings", lambda: api_settings)
    monkeypatch.setattr(deps, "_graph", None)
    first = deps.get_interview_graph()
    assert deps.get_interview_graph() is first
    assert api_settings.checkpoint_db_path.exists()
    first.checkpointer.conn.close()


# ------------------------------------------------------------------ Task 11b review fixes


def test_speaker_check_lists_every_unknown_turn(client_api, project):
    lines = [f"Line {i} about bread." for i in range(12)] + ["Hmm hard to say who said this."]
    r = upload_bytes(client_api, project, "\n\n".join(lines).encode(), name="l.txt", consent=True)
    wait_status(client_api, r.json()["id"], "awaiting_speaker_check")
    check = client_api.get(f"/api/interviews/{r.json()['id']}/speaker-check").json()
    assert len(check["turns"]) == 10  # the quick screen
    assert check["unknown_turns"] == [{"idx": 12, "text": "Hmm hard to say who said this."}]


def test_a_failed_interview_can_be_added_again(client_api_llm_breaks_once, project, api_engine):
    api = client_api_llm_breaks_once
    first = upload(api, project, "zoom.vtt", consent=True).json()["id"]
    wait_status(api, first, "failed")
    again = upload(api, project, "zoom.vtt", consent=True)
    assert again.status_code == 200  # not 409: the failed one is replaced
    wait_status(api, again.json()["id"], "done")
    with Session(api_engine) as session:
        interviews = session.exec(select(Interview).where(Interview.project_id == project)).all()
        assert [i.id for i in interviews] == [again.json()["id"]]  # the failed row is gone
        turns = session.exec(select(Turn)).all()
        assert {t.interview_id for t in turns} == {again.json()["id"]} and len(turns) == 4


def test_a_done_interview_is_still_a_duplicate(client_api, project):
    first = upload(client_api, project, "zoom.vtt", consent=True).json()["id"]
    wait_status(client_api, first, "done")
    again = upload(client_api, project, "zoom.vtt", consent=True)
    assert again.status_code == 409 and again.json() == {"existing_id": first}


def test_app_startup_fails_interviews_left_processing(api_engine, project, monkeypatch):
    stuck = make_interview(api_engine, project, status="processing")
    monkeypatch.setattr(db, "default_engine", lambda: api_engine)
    with TestClient(app):
        pass  # startup ran
    with Session(api_engine) as session:
        interview = session.get(Interview, stuck)
        assert (interview.status, interview.error) == ("failed", "interrupted")
    set_status(api_engine, stuck, "done")


def test_list_interviews_shows_status_newest_first(client_api, project):
    first = upload(client_api, project, "zoom.vtt", consent=True).json()["id"]
    wait_status(client_api, first, "done")
    second = upload(client_api, project, "wall.txt", consent=True).json()["id"]
    wait_status(client_api, second, "awaiting_speaker_check")
    rows = client_api.get(f"/api/projects/{project}/interviews").json()
    assert [r["id"] for r in rows] == [second, first]
    assert [r["status"] for r in rows] == ["awaiting_speaker_check", "done"]
    assert "turns" not in rows[0] and "content_hash" not in rows[0]
    assert client_api.get("/api/projects/999/interviews").status_code == 404
