"""Hosted sandbox mode (Task 22, spec 9.1): one SQLite copy per browser session, live-run cap.

When `settings.mode == "hosted"`, every request (beyond `/api/health`) must carry a valid UUID4
in `X-Verbatim-Session`. On first use, `demo_seed.db` is copied to `sandboxes/{sid}.db` and an
engine is opened for it. `cleanup_sandboxes` deletes sandboxes older than `sandbox_ttl_hours`.

`POST /api/demo/live-run` runs one of the three extra Fournil transcripts into the visitor's own
sandbox. A session gets `hosted_live_cap` (default 1) free live runs on the shared key; a second
run requires a bring-your-own Groq key in `X-Groq-Key`. That header is redacted from log records
and never touches the database.
"""

import hashlib
import logging
import re
import shutil
import time
import uuid
from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel
from sqlalchemy import Engine
from sqlmodel import Session, select

from verbatim import db
from verbatim.api.deps import get_interview_graph, get_llm_client
from verbatim.api.sse import broker
from verbatim.config import Settings, get_settings
from verbatim.llm.client import LlmClient
from verbatim.models import Interview, Project
from verbatim.pipeline.interview_graph import RunContext
from verbatim.pipeline.runner import start_interview
from verbatim.pipeline.service import now_utc

router = APIRouter()

_engines: dict[Path, Engine] = {}
_live_runs: dict[str, int] = {}
_lock = Lock()

_GROQ_KEY_RE = re.compile(r"gsk_[A-Za-z0-9_\-]+")
LIVE_LIMIT_MSG = "Live run limit reached — add your own free Groq key to continue"


class GroqKeyRedactor(logging.Filter):
    """Strip any `gsk_...` token (or an explicit secret) from log messages and args."""

    def __init__(self, secrets: set[str] | None = None) -> None:
        super().__init__()
        self.secrets: set[str] = secrets or set()

    def _scrub(self, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        out = _GROQ_KEY_RE.sub("[REDACTED]", value)
        for s in list(self.secrets):
            if s:
                out = out.replace(s, "[REDACTED]")
        return out

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self._scrub(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(self._scrub(a) for a in record.args)
        elif isinstance(record.args, dict):
            record.args = {k: self._scrub(v) for k, v in record.args.items()}
        return True


_redactor = GroqKeyRedactor()
logging.getLogger().addFilter(_redactor)


def remember_secret(secret: str | None) -> None:
    if secret and secret.strip():
        _redactor.secrets.add(secret.strip())


def parse_session_id(raw: str | None) -> str:
    if not raw:
        raise HTTPException(400, "X-Verbatim-Session header is required in hosted mode")
    try:
        parsed = uuid.UUID(raw)
    except ValueError:
        raise HTTPException(400, "X-Verbatim-Session must be a valid UUID4") from None
    if parsed.version != 4:
        raise HTTPException(400, "X-Verbatim-Session must be a valid UUID4")
    return str(parsed)


def sandbox_engine(session_id: str, settings: Settings) -> Engine:
    settings.sandboxes_dir.mkdir(parents=True, exist_ok=True)
    dst = (settings.sandboxes_dir / f"{session_id}.db").resolve()
    with _lock:
        if not dst.exists() and settings.demo_seed_path.is_file():
            shutil.copy2(settings.demo_seed_path, dst)
        eng = _engines.get(dst)
        if eng is None:
            eng = db.make_engine(dst)
            db.init_db(eng)
            _engines[dst] = eng
        return eng


def resolve_engine(request: Request) -> Engine:
    settings: Settings = request.app.dependency_overrides.get(get_settings, get_settings)()
    if key := request.headers.get("x-groq-key"):
        remember_secret(key)
    if settings.mode != "hosted":
        return db.default_engine()
    raw = request.headers.get("x-verbatim-session")
    if raw is None and request.method == "GET":
        # Browsers' EventSource cannot set headers: the progress stream passes ?session=.
        raw = request.query_params.get("session")
    sid = parse_session_id(raw)
    return sandbox_engine(sid, settings)


def cleanup_sandboxes(
    sandboxes_dir: Path, now: float | datetime | None = None, ttl_hours: int = 24
) -> int:
    """Delete sandbox `.db` files whose mtime is older than `ttl_hours`."""
    sandboxes_dir = Path(sandboxes_dir)
    if not sandboxes_dir.is_dir():
        return 0
    now_ts = (
        now.timestamp()
        if isinstance(now, datetime)
        else (float(now) if now is not None else time.time())
    )
    cutoff = now_ts - ttl_hours * 3600
    removed = 0
    for path in list(sandboxes_dir.glob("*.db")):
        if path.stat().st_mtime < cutoff:
            with _lock:
                eng = _engines.pop(path.resolve(), None)
                if eng is not None:
                    eng.dispose()
            path.unlink(missing_ok=True)
            removed += 1
    return removed


class LiveRunIn(BaseModel):
    extra_id: int


@router.post("/api/demo/live-run", status_code=202)
def live_run(
    body: LiveRunIn,
    request: Request,
    background: BackgroundTasks,
    session: Annotated[Session, Depends(db.get_session)],
    client: Annotated[LlmClient, Depends(get_llm_client)],
    graph: Annotated[CompiledStateGraph, Depends(get_interview_graph)],
    settings: Annotated[Settings, Depends(get_settings)],
    x_groq_key: Annotated[str | None, Header()] = None,
) -> Any:
    if body.extra_id not in (1, 2, 3):
        raise HTTPException(422, "extra_id must be 1, 2 or 3")
    sid = (
        parse_session_id(request.headers.get("x-verbatim-session"))
        if settings.mode == "hosted"
        else "local"
    )
    byo = (x_groq_key or "").strip() or None
    remember_secret(byo)
    with _lock:
        used = _live_runs.get(sid, 0)
        if byo is None and used >= settings.t.hosted_live_cap:
            raise HTTPException(429, LIVE_LIMIT_MSG)
        if byo is None:
            _live_runs[sid] = used + 1

    path = settings.extras_dir / f"extra_{body.extra_id}.vtt"
    if not path.is_file():
        raise HTTPException(404, f"Extra transcript {body.extra_id} not found")
    text = path.read_text(encoding="utf-8")
    project = session.exec(select(Project)).first()
    if project is None:
        raise HTTPException(404, "No project in sandbox")
    interview = Interview(
        project_id=project.id or 0,
        pseudonym=f"Extra Baker {body.extra_id}",
        segment=(project.segments or ["independent"])[0],
        relationship="stranger",
        language="en",
        consent_at=now_utc(),
        source_type="vtt",
        status="processing",
        content_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
    )
    session.add(interview)
    session.commit()
    session.refresh(interview)
    ctx = RunContext(
        client=client,
        engine=db.engine_for_request(request),
        settings=settings,
        emit=lambda ev: broker.publish(project.id or 0, ev),
        byo_groq_key=byo,
    )
    source = {"kind": "text", "fmt": "vtt", "text": text}
    background.add_task(start_interview, graph, ctx, interview.id or 0, source, [])
    return JSONResponse(status_code=202, content={"id": interview.id, "status": interview.status})
