"""Engine and session helpers.

`engine_for_request` is a module-level seam: hosted mode (Task 22) replaces it
to hand each browser session its own sandbox database.
"""

from collections.abc import Iterator
from pathlib import Path
from threading import Lock

from fastapi import Request
from sqlalchemy import Engine
from sqlmodel import Session, SQLModel, create_engine

from verbatim import models  # noqa: F401  (registers tables on SQLModel.metadata)
from verbatim.config import get_settings

_default_engine: Engine | None = None
_lock = Lock()


def make_engine(db_path: Path) -> Engine:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return create_engine(
        f"sqlite:///{db_path}", connect_args={"check_same_thread": False}
    )


def init_db(engine: Engine) -> None:
    SQLModel.metadata.create_all(engine)


def session_for(engine: Engine) -> Iterator[Session]:
    with Session(engine) as session:
        yield session


def default_engine() -> Engine:
    """Process-wide engine for the configured db_path, initialised once."""
    global _default_engine
    with _lock:
        if _default_engine is None:
            engine = make_engine(get_settings().db_path)
            init_db(engine)
            _default_engine = engine
        return _default_engine


def engine_for_request(request: Request) -> Engine:
    from verbatim.api.sandbox import resolve_engine

    return resolve_engine(request)


def get_session(request: Request) -> Iterator[Session]:
    yield from session_for(engine_for_request(request))
