"""Fixtures for the judgment tests: a throwaway database and a session on it."""

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine
from sqlmodel import Session

from verbatim.db import init_db, make_engine


@pytest.fixture
def engine(tmp_path) -> Iterator[Engine]:
    eng = make_engine(tmp_path / "judgment.db")
    init_db(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine) -> Iterator[Session]:
    with Session(engine) as s:
        yield s
