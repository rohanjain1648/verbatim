"""Interviews API (spec 4.4-4.6): add an interview, confirm its speakers, follow and retry it.

Uploads and pastes create the Interview row and start the per-interview graph as a background
task, so the request returns at once with `{id, status}`; progress arrives on the project's
event stream. The database holds pseudonymised text only: what these routes show the founder
is re-identified with the interview's PiiMap, locally, and never goes to a model.
"""

import hashlib
from datetime import date as date_type
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Request,
    UploadFile,
)
from fastapi.responses import JSONResponse
from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from verbatim import db
from verbatim.api.deps import get_interview_graph, get_llm_client
from verbatim.api.sse import broker
from verbatim.config import Settings, get_settings
from verbatim.domain import Relationship, Speaker
from verbatim.ingest.transcript_parsers import EmptyTranscriptError, parse_transcript
from verbatim.llm.client import LlmClient
from verbatim.models import Hypothesis, Interview, Project, Turn
from verbatim.pipeline.interview_graph import SPEAKER_CHECK_TURNS, RunContext, thread_id
from verbatim.pipeline.runner import (
    paused_turns,
    resume_interview,
    retry_interview,
    start_interview,
)
from verbatim.pipeline.service import (
    delete_interview,
    display_text,
    known_terms_for,
    now_utc,
    pii_map,
    set_status,
)

router = APIRouter()

TEXT_FORMATS = {".vtt": "vtt", ".srt": "srt", ".txt": "txt"}
AUDIO_SUFFIXES = {".mp3", ".wav", ".m4a", ".mp4", ".mpeg", ".mpga", ".webm", ".ogg", ".flac"}

Language = Literal["en", "fr"]  # the languages the pseudonymiser covers
SessionDep = Annotated[Session, Depends(db.get_session)]
ClientDep = Annotated[LlmClient, Depends(get_llm_client)]
GraphDep = Annotated[CompiledStateGraph, Depends(get_interview_graph)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
GroqKeyHeader = Annotated[str | None, Header()]


class InterviewMeta(BaseModel):
    pseudonym: str = Field(min_length=1)
    segment: str = Field(min_length=1)
    relationship: Relationship = Relationship.STRANGER
    language: Language = "en"
    date: date_type | None = None
    consent: bool = False
    known_terms: list[str] = Field(default_factory=list)
    # Never stored: only fed to the pseudonymiser so the name and company never reach a model.
    interviewee_name: str | None = None
    company: str | None = None


class PasteIn(InterviewMeta):
    text: str


class SpeakerCheckIn(BaseModel):
    interviewer_raw_speaker: str | None = None
    overrides: dict[int, Speaker] = Field(default_factory=dict)


# ------------------------------------------------------------------ helpers


def _project(session: Session, project_id: int) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Project not found")
    return project


def _require_hypotheses(session: Session, project_id: int) -> None:
    """An interview is graded against the founder's hypotheses, so there must be at least one."""
    query = select(Hypothesis.id).where(Hypothesis.project_id == project_id)
    if session.exec(query).first() is None:
        raise HTTPException(422, "Add at least one hypothesis first")


def _interview(session: Session, interview_id: int) -> Interview:
    interview = session.get(Interview, interview_id)
    if interview is None:
        raise HTTPException(404, "Interview not found")
    return interview


def _context(
    request: Request, settings: Settings, client: LlmClient, project_id: int, groq_key: str | None
) -> RunContext:
    return RunContext(
        client=client,
        engine=db.engine_for_request(request),
        settings=settings,
        emit=lambda event: broker.publish(project_id, event),
        byo_groq_key=(groq_key or "").strip() or None,
    )


def _check_transcript(text: str, fmt: str) -> None:
    try:
        parse_transcript(text, fmt)  # type: ignore[arg-type]
    except EmptyTranscriptError:
        raise HTTPException(422, "Transcript is empty") from None


def _discard_failed(
    session: Session, graph: CompiledStateGraph, settings: Settings, interview: Interview
) -> None:
    """Remove a failed interview so the same content can be added again."""
    assert interview.id is not None
    delete_interview(session, interview.id)
    session.commit()
    graph.checkpointer.delete_thread(thread_id(interview.id))  # type: ignore[union-attr]
    for audio in settings.uploads_dir.glob(f"interview-{interview.id}.*"):
        audio.unlink(missing_ok=True)


def _create(
    session: Session,
    graph: CompiledStateGraph,
    settings: Settings,
    project: Project,
    meta: InterviewMeta,
    source_type: str,
    data: bytes,
) -> Interview | JSONResponse:
    """The new Interview row, or a 409 naming the interview this content already is.

    A failed interview with the same content does not block: it is deleted (with its turns,
    cards, PII map, checkpoint and audio) and replaced, so a founder is never stuck with it.
    Consent and emptiness are checked by the caller, before anything is read or parsed.
    """
    content_hash = hashlib.sha256(data).hexdigest()
    existing = session.exec(
        select(Interview).where(
            Interview.project_id == project.id, Interview.content_hash == content_hash
        )
    ).first()
    if existing is not None and existing.status == "failed":
        _discard_failed(session, graph, settings, existing)
    elif existing is not None:
        return JSONResponse(status_code=409, content={"existing_id": existing.id})
    interview = Interview(
        project_id=project.id or 0,
        pseudonym=meta.pseudonym.strip(),
        segment=meta.segment.strip(),
        relationship=meta.relationship.value,
        date=meta.date,
        language=meta.language,
        consent_at=now_utc(),
        source_type=source_type,
        status="processing",
        content_hash=content_hash,
    )
    session.add(interview)
    session.commit()
    session.refresh(interview)
    return interview


def _started(interview: Interview) -> dict[str, Any]:
    return {"id": interview.id, "status": interview.status}


# ------------------------------------------------------------------ adding an interview


@router.post("/api/projects/{project_id}/interviews")
def upload_interview(
    project_id: int,
    request: Request,
    background: BackgroundTasks,
    session: SessionDep,
    client: ClientDep,
    graph: GraphDep,
    settings: SettingsDep,
    file: Annotated[UploadFile, File()],
    pseudonym: Annotated[str, Form(min_length=1)],
    segment: Annotated[str, Form(min_length=1)],
    relationship: Annotated[Relationship, Form()] = Relationship.STRANGER,
    language: Annotated[Language, Form()] = "en",
    consent: Annotated[bool, Form()] = False,
    known_terms: Annotated[list[str] | None, Form()] = None,
    interviewee_name: Annotated[str | None, Form()] = None,
    company: Annotated[str | None, Form()] = None,
    date: Annotated[date_type | None, Form()] = None,
    x_groq_key: GroqKeyHeader = None,
) -> Any:
    project = _project(session, project_id)
    if settings.mode == "hosted":
        raise HTTPException(403, "Uploads are available in the local install — see README")
    _require_hypotheses(session, project_id)
    meta = InterviewMeta(
        pseudonym=pseudonym, segment=segment, relationship=relationship, language=language,
        date=date, consent=consent, known_terms=known_terms or [],
        interviewee_name=interviewee_name, company=company,
    )  # fmt: skip
    if not meta.consent:
        raise HTTPException(422, "Consent is required")
    data = file.file.read()
    if not data.strip():
        raise HTTPException(422, "Transcript is empty")
    suffix = Path(file.filename or "").suffix.lower()
    source: dict[str, Any]
    if suffix in TEXT_FORMATS:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise HTTPException(422, "Transcript must be UTF-8 text") from None
        _check_transcript(text, TEXT_FORMATS[suffix])
        source = {"kind": "text", "fmt": TEXT_FORMATS[suffix], "text": text}
    elif suffix in AUDIO_SUFFIXES:
        source = {"kind": "audio"}
    else:
        raise HTTPException(422, "Unsupported file type")
    created = _create(session, graph, settings, project, meta, source.get("fmt", "audio"), data)
    if isinstance(created, JSONResponse):
        return created
    if source["kind"] == "audio":
        settings.uploads_dir.mkdir(parents=True, exist_ok=True)
        path = settings.uploads_dir / f"interview-{created.id}{suffix}"
        path.write_bytes(data)
        source["path"] = str(path)
    terms = known_terms_for(meta.interviewee_name, meta.company, meta.known_terms)
    ctx = _context(request, settings, client, project_id, x_groq_key)
    background.add_task(start_interview, graph, ctx, created.id, source, terms)
    return _started(created)


@router.post("/api/projects/{project_id}/interviews/paste")
def paste_interview(
    project_id: int,
    body: PasteIn,
    request: Request,
    background: BackgroundTasks,
    session: SessionDep,
    client: ClientDep,
    graph: GraphDep,
    settings: SettingsDep,
    x_groq_key: GroqKeyHeader = None,
) -> Any:
    project = _project(session, project_id)
    if settings.mode == "hosted":
        raise HTTPException(403, "Uploads are available in the local install — see README")
    _require_hypotheses(session, project_id)
    if not body.consent:
        raise HTTPException(422, "Consent is required")
    _check_transcript(body.text, "txt")
    created = _create(session, graph, settings, project, body, "paste", body.text.encode("utf-8"))
    if isinstance(created, JSONResponse):
        return created
    source = {"kind": "text", "fmt": "txt", "text": body.text}
    terms = known_terms_for(body.interviewee_name, body.company, body.known_terms)
    ctx = _context(request, settings, client, project_id, x_groq_key)
    background.add_task(start_interview, graph, ctx, created.id, source, terms)
    return _started(created)


# ------------------------------------------------------------------ reading an interview


@router.get("/api/projects/{project_id}/interviews")
def list_interviews(project_id: int, session: SessionDep) -> list[dict[str, Any]]:
    """The project's interviews, newest first, with their pipeline status (no turns)."""
    _project(session, project_id)
    rows = session.exec(
        select(Interview)
        .where(Interview.project_id == project_id)
        .order_by(col(Interview.id).desc())
    ).all()
    return [
        {
            "id": iv.id, "pseudonym": iv.pseudonym, "segment": iv.segment,
            "relationship": iv.relationship, "language": iv.language,
            "source_type": iv.source_type, "status": iv.status, "error": iv.error,
        }
        for iv in rows
    ]  # fmt: skip


@router.get("/api/interviews/{interview_id}")
def get_interview(interview_id: int, session: SessionDep) -> dict[str, Any]:
    interview = _interview(session, interview_id)
    mapping = pii_map(session, interview_id)
    turns = session.exec(
        select(Turn).where(Turn.interview_id == interview_id).order_by(col(Turn.idx))
    ).all()
    return {
        **interview.model_dump(exclude={"content_hash"}),
        "turns": [
            {
                "idx": t.idx,
                "speaker": t.speaker,
                "start_s": t.start_s,
                "end_s": t.end_s,
                "text": display_text(t.text_pseudo, mapping),
            }
            for t in turns
        ],
    }


# ------------------------------------------------------------------ speaker check and retry


def _awaiting_check(
    session: Session, graph: CompiledStateGraph, interview_id: int
) -> tuple[Interview, list]:
    """The interview and its guessed turns, if it is paused at the speaker check (else 409)."""
    interview = _interview(session, interview_id)
    turns = paused_turns(graph, interview_id)
    if interview.status != "awaiting_speaker_check" or turns is None:
        raise HTTPException(409, "Interview is not waiting for a speaker check")
    return interview, turns


@router.get("/api/interviews/{interview_id}/speaker-check")
def get_speaker_check(interview_id: int, session: SessionDep, graph: GraphDep) -> dict[str, Any]:
    _, turns = _awaiting_check(session, graph, interview_id)
    mapping = pii_map(session, interview_id)
    return {
        "turns": [
            {
                "idx": t.idx,
                "speaker": t.speaker.value,
                "raw_speaker": t.raw_speaker,
                "start_s": t.start_s,
                "end_s": t.end_s,
                "text": display_text(t.text, mapping),
            }
            for t in turns[:SPEAKER_CHECK_TURNS]
        ],
        "raw_speakers": list(dict.fromkeys(t.raw_speaker for t in turns if t.raw_speaker)),
        # Beyond the quick screen: every turn nobody could place. Unknown turns are never
        # evidence, so the founder should resolve them here.
        "unknown_turns": [
            {"idx": t.idx, "text": display_text(t.text, mapping)}
            for t in turns
            if t.speaker == Speaker.UNKNOWN
        ],
    }


@router.post("/api/interviews/{interview_id}/speaker-check")
def post_speaker_check(
    interview_id: int,
    body: SpeakerCheckIn,
    request: Request,
    background: BackgroundTasks,
    session: SessionDep,
    client: ClientDep,
    graph: GraphDep,
    settings: SettingsDep,
    x_groq_key: GroqKeyHeader = None,
) -> dict[str, Any]:
    interview, turns = _awaiting_check(session, graph, interview_id)
    unknown = sorted(set(body.overrides) - {t.idx for t in turns})
    if unknown:
        raise HTTPException(422, f"Unknown turn index: {unknown[0]}")
    raw = body.interviewer_raw_speaker
    if raw is not None and raw not in {t.raw_speaker for t in turns}:
        raise HTTPException(422, "Unknown speaker name")
    set_status(db.engine_for_request(request), interview_id, "processing")
    answer = {
        "interviewer_raw_speaker": raw,
        "overrides": {str(idx): speaker.value for idx, speaker in body.overrides.items()},
    }
    ctx = _context(request, settings, client, interview.project_id, x_groq_key)
    background.add_task(resume_interview, graph, ctx, interview_id, answer)
    return {"id": interview_id, "status": "processing"}


@router.post("/api/interviews/{interview_id}/retry")
def retry(
    interview_id: int,
    request: Request,
    background: BackgroundTasks,
    session: SessionDep,
    client: ClientDep,
    graph: GraphDep,
    settings: SettingsDep,
    x_groq_key: GroqKeyHeader = None,
) -> dict[str, Any]:
    interview = _interview(session, interview_id)
    if interview.status != "failed":
        raise HTTPException(409, "Only a failed interview can be retried")
    set_status(db.engine_for_request(request), interview_id, "processing")
    ctx = _context(request, settings, client, interview.project_id, x_groq_key)
    background.add_task(retry_interview, graph, ctx, interview_id)
    return {"id": interview_id, "status": "processing"}
