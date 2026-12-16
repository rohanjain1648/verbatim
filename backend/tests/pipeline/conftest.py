"""Fixtures for the per-interview graph: a throwaway database, checkpointer and settings."""

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine

from verbatim.config import Settings
from verbatim.db import init_db, make_engine
from verbatim.pipeline import interview_graph
from verbatim.pipeline.interview_graph import build_interview_graph, open_checkpointer


@pytest.fixture(autouse=True)
def no_post_process_hooks(monkeypatch) -> None:
    """These tests are about the graph itself: no hook that another task registered at import
    (the hypothesis lock, coaching) may run, or call the model, behind their back."""
    monkeypatch.setattr(interview_graph, "POST_PROCESS_HOOKS", [])


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = make_engine(tmp_path / "pipeline.db")
    init_db(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        uploads_dir=tmp_path / "uploads",
        checkpoint_db_path=tmp_path / "checkpoints.db",
    )


@pytest.fixture
def graph(settings):
    saver = open_checkpointer(settings.checkpoint_db_path)
    yield build_interview_graph(saver)
    saver.conn.close()
