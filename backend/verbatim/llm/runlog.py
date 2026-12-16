"""Run log: one entry per model call or cache hit (feeds the cost meter and evals)."""

from threading import Lock

from sqlalchemy import Engine
from sqlmodel import Session

from verbatim.models import RunLog


class RunLogger:
    """Writes `RunLog` rows and keeps the same entries in memory for `last()` / `all()`."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self._entries: list[RunLog] = []
        self._lock = Lock()

    def log(
        self,
        step: str,
        provider: str,
        model: str,
        prompt_version: str,
        tokens_in: int,
        tokens_out: int,
        latency_ms: int,
        cache_hit: bool,
        fallback_from: str | None = None,
        interview_id: int | None = None,
        project_id: int | None = None,
    ) -> RunLog:
        fields = {
            "step": step,
            "provider": provider,
            "model": model,
            "prompt_version": prompt_version,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "latency_ms": latency_ms,
            "cache_hit": cache_hit,
            "fallback_from": fallback_from,
            "interview_id": interview_id,
            "project_id": project_id,
        }
        with Session(self._engine) as session:
            row = RunLog(**fields)
            session.add(row)
            session.commit()
            at = row.at
        entry = RunLog(**fields, at=at)  # detached copy: safe to read after the session closes
        with self._lock:
            self._entries.append(entry)
        return entry

    def last(self) -> RunLog | None:
        with self._lock:
            return self._entries[-1] if self._entries else None

    def all(self) -> list[RunLog]:
        with self._lock:
            return list(self._entries)
