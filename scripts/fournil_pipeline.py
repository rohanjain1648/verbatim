"""Run the Fournil dataset through the real Verbatim pipeline (shared by the demo seed and evals).

Nothing here invents a result. Every card, coaching note, run-log row and cache entry comes
from the per-interview graph calling a real model: Groq when `VERBATIM_GROQ_API_KEY` is set,
the local Ollama models otherwise (or always, with `offline=True`).

`run_fournil(db_path, ...)` builds a fresh database at `db_path` with the Fournil project and
its three hypotheses, then adds each transcript the way the API does and runs the graph to the
end. It returns a `FournilRun` with per-interview outcomes and the rejected-draft counts the
extraction step reported (drafts whose quote could not be found verbatim in the transcript).
"""

from __future__ import annotations

import hashlib
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

FOURNIL = ROOT / "data" / "fournil"
INTERVIEWS = [f"interview_{i:02d}" for i in range(1, 9)]

_NAMED_PSEUDONYM = re.compile(r"^(?P<label>.+?)\s*\((?P<name>[^)]+)\)\s*$")


class PipelineUnavailable(RuntimeError):
    """No model can be reached, so nothing real can be produced."""


@dataclass
class InterviewOutcome:
    name: str
    interview_id: int
    status: str
    error: str | None
    seconds: float
    rejected_drafts: int = 0
    accepted_drafts: int = 0


@dataclass
class FournilRun:
    db_path: Path
    project_id: int
    outcomes: list[InterviewOutcome] = field(default_factory=list)

    @property
    def failed(self) -> list[InterviewOutcome]:
        return [o for o in self.outcomes if o.status != "done"]


def project_config() -> dict[str, Any]:
    return yaml.safe_load((FOURNIL / "project.yaml").read_text(encoding="utf-8"))


def script_meta(name: str) -> dict[str, Any]:
    raw = (FOURNIL / "scripts" / f"{name}.md").read_text(encoding="utf-8")
    return yaml.safe_load(raw.replace("\r\n", "\n").split("---\n")[1])


def split_pseudonym(pseudonym: str) -> tuple[str, str | None]:
    """'Baker A (Claire)' -> ('Baker A', 'Claire'). The name is redacted, never displayed."""
    m = _NAMED_PSEUDONYM.match(pseudonym)
    return (m["label"].strip(), m["name"].strip()) if m else (pseudonym.strip(), None)


def check_models_reachable(settings: Any, offline: bool) -> str:
    """Fail fast, before any database work, when neither Groq nor Ollama can answer."""
    import httpx

    if not offline and settings.groq_api_key is not None:
        return "groq"
    try:
        httpx.get(settings.ollama_base_url.rstrip("/") + "/models", timeout=5).raise_for_status()
    except httpx.HTTPError as exc:
        hint = (
            "Start Ollama (`ollama serve`) and pull the models in docker-compose.yml"
            if offline
            else "Set VERBATIM_GROQ_API_KEY (free key at console.groq.com) or start Ollama"
        )
        raise PipelineUnavailable(f"No model reachable ({exc.__class__.__name__}). {hint}.")
    return "ollama"


def run_fournil(
    db_path: Path,
    *,
    offline: bool = False,
    interviews: list[str] | None = None,
    log: Any = print,
    http_client_factory: Any = None,
    audio: set[str] | frozenset[str] = frozenset(),
) -> FournilRun:
    """Build `db_path` from scratch and run the Fournil transcripts through the real graph.

    Interviews named in `audio` start from their MP3 (transcribed by the pipeline) instead of
    their VTT transcript.
    """
    if offline:
        os.environ["VERBATIM_OFFLINE"] = "1"

    from sqlmodel import Session

    from verbatim.config import Settings
    from verbatim.db import init_db, make_engine
    from verbatim.llm.cache import Cache
    from verbatim.llm.client import LlmClient
    from verbatim.llm.runlog import RunLogger
    from verbatim.llm.scheduler import Scheduler
    from verbatim.models import Hypothesis, Interview, Project
    from verbatim.pipeline import hook_registry  # noqa: F401  (registers the post-process hooks)
    from verbatim.pipeline.interview_graph import (
        RunContext,
        build_interview_graph,
        open_checkpointer,
    )
    from verbatim.pipeline.runner import resume_interview, start_interview
    from verbatim.pipeline.service import known_terms_for, now_utc

    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    checkpoint_path = db_path.with_name(db_path.stem + ".checkpoints.db")
    for p in (db_path, checkpoint_path):
        if p.exists():
            p.unlink()

    settings = Settings(db_path=db_path, checkpoint_db_path=checkpoint_path)
    provider = "test" if http_client_factory else check_models_reachable(settings, offline)
    log(f"Running Fournil through the pipeline (first choice: {provider}) into {db_path}")

    engine = make_engine(db_path)
    init_db(engine)
    cfg = project_config()
    with Session(engine) as session:
        project = Project(
            name=cfg["name"],
            idea=cfg["idea"],
            segments=cfg["segments"],
            privacy_mode=cfg.get("privacy_mode", "standard"),
            interviewer_name=cfg["interviewer_name"],
        )
        session.add(project)
        session.commit()
        session.refresh(project)
        project_id = project.id or 0
        for h in cfg["hypotheses"]:
            session.add(
                Hypothesis(
                    project_id=project_id,
                    code=h["code"],
                    statement=h["statement"],
                    type=h["type"],
                    k_threshold=int(h.get("k_threshold", 3)),
                    falsify_text=h.get("falsify_text", ""),
                    prior_confidence=int(h.get("prior_confidence", 50)),
                )
            )
        session.commit()

    client = LlmClient(
        settings, Scheduler(), Cache(engine), RunLogger(engine),
        http_client_factory=http_client_factory,
    )
    saver = open_checkpointer(checkpoint_path)
    graph = build_interview_graph(saver)
    run = FournilRun(db_path=db_path, project_id=project_id)

    try:
        for name in interviews or INTERVIEWS:
            meta = script_meta(name)
            label, real_name = split_pseudonym(meta["pseudonym"])
            text = (FOURNIL / "transcripts" / f"{name}.vtt").read_text(encoding="utf-8")
            from_audio = name in audio
            raw = (FOURNIL / "audio" / f"{name}.mp3").read_bytes() if from_audio else text.encode()
            with Session(engine) as session:
                interview = Interview(
                    project_id=project_id,
                    pseudonym=label,
                    segment=meta["segment"],
                    relationship=meta["relationship"],
                    language=meta["language"],
                    consent_at=now_utc(),
                    source_type="audio" if from_audio else "vtt",
                    status="processing",
                    content_hash=hashlib.sha256(raw).hexdigest(),
                )
                session.add(interview)
                session.commit()
                session.refresh(interview)
                interview_id = interview.id or 0

            counts = {"rejected": 0, "cards": 0}

            def emit(event: dict[str, Any], counts: dict[str, int] = counts) -> None:
                detail = event.get("detail") or {}
                if event.get("step") == "extract" and isinstance(detail, dict):
                    counts["rejected"] += int(detail.get("rejected", 0))
                    counts["cards"] += int(detail.get("cards", 0))

            ctx = RunContext(client=client, engine=engine, settings=settings, emit=emit)
            started = time.monotonic()
            source: dict[str, Any] = {"kind": "text", "fmt": "vtt", "text": text}
            if from_audio:
                # The pipeline deletes uploaded audio once transcribed: hand it a copy.
                copy = db_path.with_name(f"{db_path.stem}.{name}.mp3")
                copy.write_bytes(raw)
                source = {"kind": "audio", "path": str(copy)}
            status = start_interview(
                graph, ctx, interview_id, source, known_terms_for(real_name, None, None)
            )
            if status == "awaiting_speaker_check":
                # The transcripts carry the interviewer's name, so the founder would confirm the
                # guess as is. Resume with no overrides: the model's own labels stand.
                status = resume_interview(graph, ctx, interview_id, {"overrides": {}})
            with Session(engine) as session:
                error = session.get(Interview, interview_id).error  # type: ignore[union-attr]
            outcome = InterviewOutcome(
                name=name,
                interview_id=interview_id,
                status=status,
                error=error,
                seconds=round(time.monotonic() - started, 2),
                rejected_drafts=counts["rejected"],
                accepted_drafts=counts["cards"],
            )
            run.outcomes.append(outcome)
            log(f"  {name}: {status} in {outcome.seconds}s"
                f" ({counts['cards']} cards, {counts['rejected']} rejected drafts)"
                + (f" — {error}" if error else ""))
    finally:
        saver.conn.close()
        engine.dispose()
        checkpoint_path.unlink(missing_ok=True)
    return run
